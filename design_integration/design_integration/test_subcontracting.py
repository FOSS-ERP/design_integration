import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import ANY, Mock, patch

from design_integration.design_integration import subcontracting


class Row(SimpleNamespace):
	def get(self, key, default=None):
		return getattr(self, key, default)


class Doc(SimpleNamespace):
	def get(self, key, default=None):
		return getattr(self, key, default)


class Meta:
	def __init__(self, fields):
		self.fields = set(fields)

	def has_field(self, fieldname):
		return fieldname in self.fields


class TestSubcontractingRawMaterialDetails(TestCase):
	def test_get_subcontract_raw_materials_combines_same_raw_material(self):
		rows = [
			{
				"item_code": "RM-1",
				"item_name": "Sheet 1",
				"description": "Sheet 1",
				"stock_uom": "Kg",
				"qty_consumed_per_unit": 2,
			},
			{
				"item_code": "RM-1",
				"item_name": "Sheet 1",
				"description": "Sheet 1",
				"stock_uom": "Kg",
				"qty_consumed_per_unit": 3,
			},
			{
				"item_code": "RM-2",
				"item_name": "Nut",
				"description": "Nut",
				"stock_uom": "Nos",
				"qty_consumed_per_unit": 4,
			},
		]

		frappe = SimpleNamespace(
			db=SimpleNamespace(get_value=Mock(return_value="BOM-FG-001"), exists=Mock(return_value=True)),
			get_all=Mock(return_value=rows),
			throw=Mock(side_effect=Exception),
		)
		with patch.object(subcontracting, "frappe", frappe):
			materials = subcontracting.get_subcontract_raw_materials.__wrapped__("FG-001", "BOM-FG-001", 2)

		self.assertEqual(len(materials), 2)
		self.assertEqual(materials[0]["item_code"], "RM-1")
		self.assertEqual(materials[0]["qty_per_unit"], 5)
		self.assertEqual(materials[0]["qty"], 10)
		self.assertEqual(materials[1]["item_code"], "RM-2")
		self.assertEqual(materials[1]["qty"], 8)

	def test_purchase_order_sync_stores_fg_and_raw_material_details_per_row(self):
		row = Row(
			item_code="SERVICE-001",
			fg_item="FG-001",
			fg_item_qty=3,
			qty=1,
			bom="BOM-FG-001",
			include_exploded_items=1,
			meta=Meta(["custom_fg_item", "custom_fg_item_qty", "custom_subcontract_raw_materials"]),
		)
		doc = Doc(doctype="Purchase Order", is_subcontracted=1, items=[row])

		with patch.object(
			subcontracting,
			"_get_subcontract_raw_materials",
			return_value=[{"item_code": "RM-1", "qty": 6, "qty_per_unit": 2}],
		) as get_materials:
			subcontracting.sync_subcontract_raw_material_details(doc)

		get_materials.assert_called_once_with("FG-001", "BOM-FG-001", 3, 1, ANY)
		self.assertEqual(row.custom_fg_item, "FG-001")
		self.assertEqual(row.custom_fg_item_qty, 3)
		self.assertEqual(json.loads(row.custom_subcontract_raw_materials)[0]["qty"], 6)

	def test_purchase_receipt_sync_converts_service_qty_back_to_fg_qty(self):
		row = Row(
			item_code="SERVICE-001",
			qty=0.5,
			bom="BOM-FG-001",
			purchase_order_item="POI-001",
			include_exploded_items=1,
			meta=Meta(["custom_fg_item", "custom_fg_item_qty", "custom_subcontract_raw_materials"]),
		)
		doc = Doc(doctype="Purchase Receipt", is_subcontracted=1, items=[row])
		po_values = {
			"fg_item": "FG-001",
			"fg_item_qty": 10,
			"qty": 2,
			"custom_fg_item": None,
			"custom_fg_item_qty": None,
			"custom_subcontract_raw_materials": "",
		}

		frappe = SimpleNamespace(get_all=Mock(return_value=[dict(po_values, name="POI-001")]))
		with patch.object(subcontracting, "frappe", frappe), \
			patch.object(
				subcontracting,
				"_get_subcontract_raw_materials",
				return_value=[{"item_code": "RM-1", "qty": 5, "qty_per_unit": 2}],
			) as get_materials:
			subcontracting.sync_subcontract_raw_material_details(doc)

		get_materials.assert_called_once_with("FG-001", "BOM-FG-001", 2.5, 1, ANY)
		self.assertEqual(row.custom_fg_item, "FG-001")
		self.assertEqual(row.custom_fg_item_qty, 2.5)
		self.assertEqual(json.loads(row.custom_subcontract_raw_materials)[0]["item_code"], "RM-1")

	def test_subcontracting_receipt_ignores_generated_sheet_scrap_value(self):
		fg_row = Row(
			name="SCR-ITEM-1",
			item_code="PRT000085",
			is_scrap_item=0,
			bom="BOM-PRT000085-001",
			qty=1,
			rm_cost_per_qty=0,
			service_cost_per_qty=5,
			additional_cost_per_qty=0,
			scrap_cost_per_qty=250,
			rate=-245,
			amount=-245,
		)
		scrap_row = Row(
			name="SCR-SCRAP-1",
			item_code="RM-SHEET",
			is_scrap_item=1,
			reference_name="SCR-ITEM-1",
			qty=1,
			rate=250,
			amount=250,
			base_rate=250,
			base_amount=250,
			taxable_value=250,
			net_amount=250,
			base_net_amount=250,
			rm_cost_per_qty=0,
			service_cost_per_qty=0,
			additional_cost_per_qty=0,
			scrap_cost_per_qty=0,
		)

		def calculate_items_qty_and_amount():
			fg_row.rate = fg_row.rm_cost_per_qty + fg_row.service_cost_per_qty + fg_row.additional_cost_per_qty - fg_row.scrap_cost_per_qty
			fg_row.amount = fg_row.qty * fg_row.rate

		doc = Doc(
			doctype="Subcontracting Receipt",
			items=[fg_row, scrap_row],
			calculate_items_qty_and_amount=calculate_items_qty_and_amount,
		)
		bom = SimpleNamespace(
			item="PRT000085",
			items=[Row(item_code="RM-SHEET")],
			scrap_items=[Row(item_code="RM-SHEET", stock_qty=1)],
			get=lambda key: getattr(bom, key),
		)
		frappe = SimpleNamespace(db=SimpleNamespace(exists=Mock(return_value=True)), get_doc=Mock(return_value=bom))

		with patch.object(subcontracting, "frappe", frappe):
			subcontracting.remove_subcontracting_receipt_scrap_value(doc)

		self.assertEqual(scrap_row.rate, 0)
		self.assertEqual(scrap_row.amount, 0)
		self.assertEqual(scrap_row.taxable_value, 0)
		self.assertEqual(scrap_row.net_amount, 0)
		self.assertEqual(scrap_row.base_net_amount, 0)
		self.assertEqual(fg_row.scrap_cost_per_qty, 0)
		self.assertEqual(fg_row.rate, 5)
		self.assertEqual(fg_row.amount, 5)
		self.assertEqual(fg_row.taxable_value, 5)

	def test_subcontracting_receipt_keeps_non_generated_scrap_value(self):
		fg_row = Row(name="SCR-ITEM-1", is_scrap_item=0, bom="BOM-NORMAL-001", scrap_cost_per_qty=250)
		scrap_row = Row(
			name="SCR-SCRAP-1",
			is_scrap_item=1,
			reference_name="SCR-ITEM-1",
			rate=250,
			amount=250,
		)
		doc = Doc(doctype="Subcontracting Receipt", items=[fg_row, scrap_row])
		bom = SimpleNamespace(item="NORMAL-ITEM", items=[Row(item_code="RM-SHEET")], scrap_items=[Row(item_code="RM-SHEET", stock_qty=1)], get=lambda key: getattr(bom, key))
		frappe = SimpleNamespace(db=SimpleNamespace(exists=Mock(return_value=True)), get_doc=Mock(return_value=bom))

		with patch.object(subcontracting, "frappe", frappe):
			subcontracting.remove_subcontracting_receipt_scrap_value(doc)

		self.assertEqual(scrap_row.rate, 250)
		self.assertEqual(scrap_row.amount, 250)
		self.assertEqual(fg_row.scrap_cost_per_qty, 250)

	def test_purchase_receipt_sync_queries_each_po_item_and_bom_once(self):
		meta = Meta(["custom_fg_item", "custom_fg_item_qty", "custom_subcontract_raw_materials"])
		rows = [
			Row(item_code="SERVICE-001", qty=qty, purchase_order_item=f"POI-{i % 2}", include_exploded_items=1, meta=meta)
			for i, qty in enumerate([1, 2, 3, 4])
		]
		doc = Doc(doctype="Purchase Receipt", is_subcontracted=1, items=rows)
		po_rows = [
			{"name": "POI-0", "fg_item": "FG-001", "fg_item_qty": 2, "qty": 1},
			{"name": "POI-1", "fg_item": "FG-001", "fg_item_qty": 4, "qty": 2},
		]
		bom_rows = [{"item_code": "RM-1", "item_name": "Sheet", "description": "Sheet", "stock_uom": "Kg", "qty_consumed_per_unit": 1.5}]

		def get_all(doctype, **kwargs):
			return po_rows if doctype == "Purchase Order Item" else bom_rows

		frappe = SimpleNamespace(
			get_all=Mock(side_effect=get_all),
			db=SimpleNamespace(get_value=Mock(return_value="BOM-FG-001"), exists=Mock(return_value=True)),
			throw=Mock(side_effect=Exception),
		)
		with patch.object(subcontracting, "frappe", frappe):
			subcontracting.sync_subcontract_raw_material_details(doc)

		# 1 query for all PO items + 1 query for the shared BOM, instead of 3-4 per row.
		self.assertEqual(frappe.get_all.call_count, 2)
		frappe.db.get_value.assert_called_once_with("Item", "FG-001", "default_bom")
		frappe.db.exists.assert_called_once_with("BOM", "BOM-FG-001")
		# FG qty per row = row qty * po fg_item_qty / po qty -> 2, 4, 6, 8
		self.assertEqual([r.custom_fg_item_qty for r in rows], [2, 4, 6, 8])
		self.assertEqual([json.loads(r.custom_subcontract_raw_materials)[0]["qty"] for r in rows], [3, 6, 9, 12])

