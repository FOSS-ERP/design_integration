import os
import tempfile
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from openpyxl import Workbook

from design_integration.design_integration.doctype.design_request_item import design_request_item as dri


class TestDesignRequestItem(TestCase):
	def test_preserve_generated_item_code_after_external_naming_hook(self):
		item = SimpleNamespace(
			name="PEL-C-E1-SNT-0056",
			item_code="PEL-C-E1-SNT-0056",
			flags={"design_generated_item_code": "PRT000621"},
		)

		dri.preserve_generated_item_code(item)

		self.assertEqual(item.name, "PRT000621")
		self.assertEqual(item.item_code, "PRT000621")

	def make_workbook(self, rows):
		wb = Workbook()
		ws = wb.active
		ws.title = "SUB BOM LIST"
		for row in rows:
			ws.append(row)
		tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx")
		wb.save(tmp.name)
		tmp.close()
		self.addCleanup(lambda: os.path.exists(tmp.name) and os.unlink(tmp.name))
		return tmp.name

	def test_parse_multiple_sub_assemblies(self):
		path = self.make_workbook([
			["Part No", "Part Name", "Qty", "UOM", "Type"],
			["SA-001", "LEG TUBE ASM", 4, "Nos", "SUB ASSY"],
			["PART-001", "LEG TUBE", 1, "Nos", "PART"],
			["PART-002", "M6 ROUND INSERT", 6, "Nos", "PART"],
			["SA-002", "SHELF ASM", 2, "Nos", "SUB ASSY"],
			["PART-003", "SHELF", 1, "Nos", "PART"],
		])

		parsed = dri._parse_bom_workbook(path, "FG-001")

		self.assertEqual(parsed["fg_item_code"], "FG-001")
		self.assertEqual(parsed["selected_sheet"], "SUB BOM LIST")
		self.assertEqual(len(parsed["assemblies"]), 2)
		self.assertEqual(parsed["assemblies"][0]["components"][1]["source_part_no"], "PART-002")

	def test_main_assembly_rows_become_direct_fg_components(self):
		path = self.make_workbook([
			["Part No", "Part Name", "Qty", "UOM", "Type"],
			["SA-001", "LEG TUBE ASM", 4, "Nos", "SUB ASSY"],
			["PART-001", "LEG TUBE", 1, "Nos", "PART"],
			["SA-002", "SHELF ASM", 2, "Nos", "SUB ASSY"],
			["PART-002", "SHELF", 1, "Nos", "PART"],
			["FAST-001", "RIVET", 10, "Nos", "MAIN ASSY"],
			["PART-003", "SHELF CLIP", 1, "Nos", "PART"],
		])

		parsed = dri._parse_bom_workbook(path, "FG-001")

		self.assertEqual(len(parsed["assemblies"]), 2)
		self.assertEqual(parsed["main_components"][0]["source_part_no"], "FAST-001")
		self.assertEqual(parsed["main_components"][0]["qty"], 10)
		self.assertEqual(parsed["assemblies"][1]["components"][-1]["source_part_no"], "PART-003")

	def test_parse_part_number_description_sheet(self):
		path = self.make_workbook([
			["FG"],
			[None, "Item Code", "UOM"],
			[None, "FG-001", "Nos"],
			[],
			["ITEM NO.", "PART NUMBER.", "", "PART DESCRIPTION", "DESCRIPTION", "Bounding Box Length", "Bounding Box Width", "MATERIAL", "Sheet Metal Thickness", "Mass", "QTY.", "GROSS WEIGHT"],
			[1, "SKIRTING ASM", "", "SKIRTING ASM", "SUB ASSY", "", "", "", "", "", 1, ""],
			[None, "PANEL-001", "RM-001", "FRONT SKIRTING PANEL", "Sheet", 1410, 185.79, "AISI430 #4", 1, 2.03, 2, 2.62],
		])

		parsed = dri._parse_bom_workbook(path, "FG-001")

		self.assertEqual(parsed["assemblies"][0]["source_part_no"], "SKIRTING ASM")
		self.assertEqual(parsed["assemblies"][0]["part_name"], "SKIRTING ASM")
		self.assertEqual(parsed["assemblies"][0]["components"][0]["part_name"], "FRONT SKIRTING PANEL")
		self.assertEqual(parsed["assemblies"][0]["components"][0]["erp_item_code"], "RM-001")
		self.assertEqual(parsed["assemblies"][0]["components"][0]["gross_weight"], 2.62)
		self.assertEqual(parsed["assemblies"][0]["components"][0]["bounding_box_length"], 1410)

	def test_parse_sheet_with_blank_qty_header_after_mass(self):
		path = self.make_workbook([
			["ITEM NO", "Part Number", "ASM/PART NAME", "Description", "Bounding Box Length", "Bounding Box Width", "MATERIAL", "Sheet Metal Thickness", "Mass", ""],
			[1, "CP-CB-01-120-60-85-01", "BOTTOM ASM", "SUB ASSY", "", "", "", "", "", 1],
			["", "CP-CB-01-120-60-85-01-01", "BOTTOM PANEL", "Sheet", 1320.38, 585.89, "AISI304 #4", 1, 6.27, 1],
		])

		parsed = dri._parse_bom_workbook(path, "FG-001")

		self.assertEqual(parsed["assemblies"][0]["source_part_no"], "CP-CB-01-120-60-85-01")
		self.assertEqual(parsed["assemblies"][0]["qty_in_fg"], 1)
		self.assertEqual(parsed["assemblies"][0]["components"][0]["qty"], 1)

	def test_parse_sheet_with_missing_qty_header_shows_qty_error(self):
		table = [
			["ITEM NO", "Part Number", "ASM/PART NAME", "Description", "Bounding Box Length", "Bounding Box Width", "MATERIAL", "Sheet Metal Thickness", "Mass"],
			[1, "CP-CB-01-120-60-85-01", "BOTTOM ASM", "SUB ASSY", "", "", "", "", ""],
		]

		with patch.object(dri, "_", lambda message: message), \
			patch.object(dri, "frappe", SimpleNamespace(throw=lambda message: (_ for _ in ()).throw(Exception(message)))):
			with self.assertRaises(Exception) as context:
				dri._parse_table_rows(table)

		self.assertIn("QTY column is missing", str(context.exception))

	def test_nested_assembly_graph_uses_exact_part_number(self):
		parsed = {
			"assemblies": [
				{"source_part_no": "MAIN", "components": [{"source_part_no": "LEG"}, {"source_part_no": "TOP"}]},
				{"source_part_no": "LEG", "components": [{"source_part_no": "TUBE"}]},
			]
		}

		graph = dri._build_dependency_graph(parsed)

		self.assertEqual(graph["MAIN"], {"LEG"})
		self.assertEqual(graph["LEG"], set())

	def test_missing_child_items_created_using_existing_insert_path(self):
		design_item = SimpleNamespace(item_code="SRC-001", new_item_code="FG-001", uom="Nos")
		parsed = {
			"assemblies": [
				{
					"source_key": "row:1",
					"source_part_no": "SA-001",
					"part_name": "LEG TUBE ASM",
					"uom": "Nos",
					"components": [{"source_key": "row:2", "source_part_no": "PART-001", "part_name": "LEG TUBE", "uom": "Nos"}],
				}
			]
		}

		with patch.object(dri, "_find_mapped_item", return_value=None), \
			patch.object(dri, "_find_existing_item", return_value=None), \
			patch.object(dri.frappe, "has_permission", return_value=True), \
			patch.object(dri, "_get_generated_item_code_for_row", side_effect=["000001", "000002"]), \
			patch.object(dri, "_create_missing_item", side_effect=["000001", "000002"]), \
			patch.object(dri, "_assign_generated_item_barcode", side_effect=["000001", "000002"]):
			source_to_item, summary = dri._resolve_or_create_items(design_item, parsed)

		self.assertEqual(source_to_item["row:1"], "000001")
		self.assertEqual(source_to_item["row:2"], "000002")
		self.assertEqual(summary["created"], ["000001", "000002"])
		self.assertEqual(
			summary["barcodes"],
			[
				{"item_code": "000001", "barcode": "000001", "barcode_type": "CODE-39", "item_name": "LEG TUBE ASM"},
				{"item_code": "000002", "barcode": "000002", "barcode_type": "CODE-39", "item_name": "LEG TUBE"},
			],
		)

	def test_duplicate_missing_part_names_create_distinct_generated_items(self):
		design_item = SimpleNamespace(item_code="SRC-001", new_item_code="FG-001", uom="Nos")
		parsed = {
			"assemblies": [
				{"source_key": "row:5", "source_part_no": "SIDE ASM", "part_name": "SIDE ASM", "uom": "Nos", "components": []},
				{"source_key": "row:9", "source_part_no": "SIDE ASM", "part_name": "SIDE ASM", "uom": "Nos", "components": []},
			]
		}

		with patch.object(dri, "_find_existing_item", return_value=None), \
			patch.object(dri.frappe, "has_permission", return_value=True), \
			patch.object(dri, "_get_generated_item_code_for_row", side_effect=["000010", "000011"]), \
			patch.object(dri, "_create_missing_item", side_effect=["000010", "000011"]), \
			patch.object(dri, "_assign_generated_item_barcode", side_effect=["000010", "000011"]):
			source_to_item, summary = dri._resolve_or_create_items(design_item, parsed)

		self.assertEqual(source_to_item["row:5"], "000010")
		self.assertEqual(source_to_item["row:9"], "000011")
		self.assertEqual(summary["created"], ["000010", "000011"])

	def test_sheet_rows_use_prt_item_code_and_barcode(self):
		design_item = SimpleNamespace(item_code="SRC-001", new_item_code="FG-001", uom="Nos")
		parsed = {
			"assemblies": [
				{
					"source_key": "row:1",
					"source_part_no": "SA-001",
					"part_name": "SHELF ASM",
					"uom": "Nos",
					"components": [
						{
							"source_key": "row:2",
							"source_part_no": "SHELF",
							"part_name": "SHELF",
							"row_type": "Sheet",
							"uom": "Nos",
						}
					],
				}
			]
		}

		with patch.object(dri, "_find_existing_item", return_value=None), \
			patch.object(dri, "_find_mapped_item", return_value={"erp_item": "RM-001", "material_density": 8}), \
			patch.object(dri.frappe, "has_permission", return_value=True), \
			patch.object(dri, "_get_next_generated_sub_assembly_code", return_value="SUB00001"), \
			patch.object(dri, "_get_next_generated_part_code", return_value="PRT002663"), \
			patch.object(dri, "_create_missing_item", side_effect=["SUB00001", "PRT002663"]), \
			patch.object(dri, "_assign_generated_item_barcode", side_effect=["SUB00001", "PRT002663"]):
			source_to_item, summary = dri._resolve_or_create_items(design_item, parsed)

		self.assertEqual(source_to_item["row:1"], "SUB00001")
		self.assertEqual(source_to_item["row:2"], "PRT002663")
		self.assertEqual(
			summary["barcodes"],
			[
				{"item_code": "SUB00001", "barcode": "SUB00001", "barcode_type": "CODE-39", "item_name": "SHELF ASM"},
				{"item_code": "PRT002663", "barcode": "PRT002663", "barcode_type": "CODE-39", "item_name": "SHELF"},
			],
		)

	def test_existing_child_items_reused(self):
		design_item = SimpleNamespace(item_code="SRC-001", new_item_code="FG-001", uom="Nos")
		parsed = {
			"assemblies": [
				{
					"source_key": "row:1",
					"source_part_no": "SA-001",
					"part_name": "LEG TUBE ASM",
					"uom": "Nos",
					"components": [{"source_key": "row:2", "source_part_no": "PART-001", "part_name": "LEG TUBE", "uom": "Nos"}],
				}
			]
		}

		with patch.object(dri, "_find_mapped_item", return_value=None), \
			patch.object(dri, "_find_existing_item", side_effect=["SA-001", "PART-001"]):
			source_to_item, summary = dri._resolve_or_create_items(design_item, parsed)

		self.assertEqual(source_to_item["row:1"], "SA-001")
		self.assertEqual(source_to_item["row:2"], "PART-001")
		self.assertEqual(summary["reused"], ["SA-001", "PART-001"])
		self.assertEqual(summary["barcodes"], [])

	def test_existing_sheet_item_reused_after_mapping_lookup(self):
		design_item = SimpleNamespace(item_code="SRC-001", new_item_code="FG-001", uom="Nos")
		parsed = {
			"assemblies": [
				{
					"source_key": "row:1",
					"source_part_no": "SA-001",
					"part_name": "LEG TUBE ASM",
					"uom": "Nos",
					"components": [
						{
							"source_key": "row:2",
							"source_part_no": "P-SY-SA-0016",
							"part_name": "SHELF CORNER CLAMP",
							"row_type": "Sheet",
							"uom": "Nos",
						}
					],
				}
			]
		}

		with patch.object(dri, "_find_existing_item", side_effect=["SA-001", "P-SY-SA-0016"]), \
			patch.object(dri, "_find_mapped_item", return_value={"erp_item": "RM-SHEET-1.5MM", "material_density": 8.5}):
			source_to_item, summary = dri._resolve_or_create_items(design_item, parsed)

		self.assertEqual(source_to_item["row:2"], "P-SY-SA-0016")
		self.assertEqual(summary["reused"], ["SA-001", "P-SY-SA-0016"])
		self.assertEqual(parsed["assemblies"][0]["components"][0]["raw_material_item_code"], "RM-SHEET-1.5MM")

	def test_cancelled_requires_sku_and_bom(self):
		doc = SimpleNamespace(
			design_status="Cancelled",
			sku_generated=1,
			item_created=1,
			new_item_code="FG-001",
			bom_created=0,
			bom_name="",
		)

		with patch.object(dri.frappe, "throw", side_effect=Exception("blocked")):
			with self.assertRaises(Exception):
				dri.DesignRequestItem.validate_terminal_status_requirements(doc)

	def test_existing_item_duplicate_part_number_can_have_sheet_description_variants(self):
		errors = []
		seen = {}

		with patch.object(dri, "_find_existing_item", return_value="5-FST-SS-4/12MM-RVT"):
			dri._track_duplicate_source(
				{"source_part_no": "5-FST-SS-4/12MM-RVT", "part_name": "M4 AL RIVET", "uom": "Nos"},
				seen,
				errors,
			)
			dri._track_duplicate_source(
				{"source_part_no": "5-FST-SS-4/12MM-RVT", "part_name": "M4 AL RIVET ", "uom": ""},
				seen,
				errors,
			)

		self.assertEqual(errors, [])

	def test_mapping_normalizes_material_hash_spacing(self):
		self.assertEqual(dri._normalize_mapping_value("AISI430#4"), dri._normalize_mapping_value("AISI430 #4"))

	def test_next_generated_part_barcode_uses_prt_six_digit_sequence(self):
		with patch.object(dri.frappe, "db", SimpleNamespace(sql=lambda _query: [["PRT002662"]])):
			self.assertEqual(dri._get_next_generated_part_barcode(), "PRT002663")

	def test_generated_sku_barcode_csv_contains_only_generated_rows(self):
		csv_content = dri._format_generated_sku_barcode_csv(
			[
				{"item_code": "SKU-001", "barcode": "000001", "barcode_type": "CODE-39"},
				{"item_code": "SKU-002", "barcode": "000002", "barcode_type": "CODE-39"},
			]
		)

		self.assertIn("Item Code,Barcode,Barcode Type", csv_content)
		self.assertIn("SKU-001,000001,CODE-39", csv_content)
		self.assertIn("SKU-002,000002,CODE-39", csv_content)

	def test_child_bom_created_before_parent_and_fg(self):
		design_item = SimpleNamespace(item_code="SRC-001", new_item_code="FG-001", company="Test Company")
		parsed = {
			"assemblies": [
				{
					"source_part_no": "MAIN",
					"qty_in_fg": 1,
					"uom": "Nos",
					"components": [{"source_part_no": "LEG", "qty": 2, "uom": "Nos", "source_row": 2}],
				},
				{
					"source_part_no": "LEG",
					"qty_in_fg": 1,
					"uom": "Nos",
					"components": [{"source_part_no": "TUBE", "qty": 1, "uom": "Nos", "source_row": 4}],
				},
			]
		}
		source_to_item = {"MAIN": "ITEM-MAIN", "LEG": "ITEM-LEG", "TUBE": "ITEM-TUBE"}
		created_for = []

		def fake_bom(item_code, company, quantity, rows, is_default=0):
			created_for.append(item_code)
			return f"BOM-{item_code}", False

		with patch.object(dri, "_get_default_bom", return_value=None), \
			patch.object(dri, "_make_bom_row", side_effect=lambda item, qty, uom, child, row: {"item_code": item, "qty": qty, "uom": uom, "bom_no": child}), \
			patch.object(dri, "_get_or_create_submitted_bom", side_effect=fake_bom):
			assembly_boms, summary = dri._create_bom_hierarchy(design_item, parsed, source_to_item)

		self.assertEqual(created_for, ["ITEM-LEG", "ITEM-MAIN", "FG-001"])
		self.assertEqual(assembly_boms["__fg__"], "BOM-FG-001")
		self.assertIn("BOM-FG-001", summary["created"])

	def test_main_components_are_added_to_final_fg_bom(self):
		design_item = SimpleNamespace(item_code="SRC-001", new_item_code="FG-001", company="Test Company")
		parsed = {
			"assemblies": [
				{
					"source_part_no": "SA-001",
					"qty_in_fg": 4,
					"uom": "Nos",
					"components": [{"source_part_no": "PART-001", "qty": 1, "uom": "Nos", "source_row": 2}],
				}
			],
			"main_components": [
				{"source_part_no": "FAST-001", "part_name": "M5 HEX INSERT", "qty": 2, "uom": "Nos", "source_row": 3}
			],
		}
		source_to_item = {"SA-001": "ITEM-SA", "PART-001": "ITEM-PART", "FAST-001": "5-FST-5MM-IN-HX-NT"}
		captured_rows = {}

		def fake_bom(item_code, company, quantity, rows, is_default=0):
			captured_rows[item_code] = rows
			return f"BOM-{item_code}", False

		with patch.object(dri, "_get_default_bom", return_value=None), \
			patch.object(dri, "_make_bom_row", side_effect=lambda item, qty, uom, child, row: {"item_code": item, "qty": qty, "uom": uom, "bom_no": child}), \
			patch.object(dri, "_get_or_create_submitted_bom", side_effect=fake_bom):
			dri._create_bom_hierarchy(design_item, parsed, source_to_item)

		self.assertEqual(
			[(row["item_code"], row["qty"], row["bom_no"]) for row in captured_rows["FG-001"]],
			[("ITEM-SA", 4, "BOM-ITEM-SA"), ("5-FST-5MM-IN-HX-NT", 2, None)],
		)

	def test_duplicate_generated_assembly_names_create_separate_boms(self):
		design_item = SimpleNamespace(item_code="SRC-001", new_item_code="FG-001", company="Test Company")
		parsed = {
			"assemblies": [
				{
					"source_key": "row:5",
					"source_part_no": "SIDE ASM",
					"part_name": "SIDE ASM",
					"qty_in_fg": 1,
					"uom": "Nos",
					"components": [{"source_key": "row:6", "source_part_no": "SIDE PANEL", "qty": 1, "uom": "Nos", "source_row": 6}],
				},
				{
					"source_key": "row:9",
					"source_part_no": "SIDE ASM",
					"part_name": "SIDE ASM",
					"qty_in_fg": 1,
					"uom": "Nos",
					"components": [{"source_key": "row:10", "source_part_no": "SIDE PANEL", "qty": 1, "uom": "Nos", "source_row": 10}],
				},
			],
			"main_components": [],
		}
		source_to_item = {"row:5": "000010", "row:6": "000011", "row:9": "000012", "row:10": "000013"}
		created_for = []

		def fake_bom(item_code, company, quantity, rows, is_default=0):
			created_for.append(item_code)
			return f"BOM-{item_code}", False

		with patch.object(dri, "_get_default_bom", return_value=None), \
			patch.object(dri, "_make_bom_row", side_effect=lambda item, qty, uom, child, row: {"item_code": item, "qty": qty, "uom": uom, "bom_no": child}), \
			patch.object(dri, "_get_or_create_submitted_bom", side_effect=fake_bom):
			assembly_boms, summary = dri._create_bom_hierarchy(design_item, parsed, source_to_item)

		self.assertEqual(created_for, ["000010", "000012", "FG-001"])
		self.assertEqual(assembly_boms["row:5"], "BOM-000010")
		self.assertEqual(assembly_boms["row:9"], "BOM-000012")
		self.assertIn("BOM-FG-001", summary["created"])

	def test_sheet_rows_create_child_boms_from_mapped_raw_material(self):
		design_item = SimpleNamespace(item_code="SRC-001", new_item_code="FG-001", company="Test Company")
		parsed = {
			"assemblies": [
				{
					"source_part_no": "MAIN",
					"qty_in_fg": 1,
					"uom": "Nos",
					"components": [
						{
							"source_part_no": "PANEL-1",
							"part_name": "Front Panel",
							"row_type": "Sheet",
							"sheet_metal_thickness": "1",
							"material": "AISI430 #4",
							"bounding_box_length": 1410,
							"bounding_box_width": 185.79,
							"qty": 2,
							"uom": "Kg",
							"mass": 2.03,
							"gross_weight": 2.62,
							"raw_material_item_code": "RM-SHEET-1MM",
							"raw_material_density": 8,
							"source_row": 2,
						},
						{
							"source_part_no": "PANEL-2",
							"part_name": "Side Panel",
							"row_type": "Sheet",
							"sheet_metal_thickness": "1",
							"material": "AISI430 #4",
							"bounding_box_length": 669.3,
							"bounding_box_width": 185.79,
							"qty": 2,
							"uom": "Kg",
							"mass": 0.95,
							"gross_weight": 1.243,
							"raw_material_item_code": "RM-SHEET-1MM",
							"raw_material_density": 8,
							"source_row": 3,
						},
					],
				}
			]
		}
		captured_rows = {}
		captured_scrap_rows = {}
		created_for = []

		def fake_bom(item_code, company, quantity, rows, is_default=0, scrap_rows=None):
			created_for.append(item_code)
			captured_rows[item_code] = rows
			captured_scrap_rows[item_code] = scrap_rows or []
			return f"BOM-{item_code}", False

		source_to_item = {"MAIN": "ITEM-MAIN", "PANEL-1": "SF-PANEL-1", "PANEL-2": "SF-PANEL-2"}
		with patch.object(dri, "_get_default_bom", return_value=None), \
			patch.object(dri.frappe, "db", SimpleNamespace(get_value=lambda *args, **kwargs: "Kg")), \
			patch.object(dri, "_make_bom_row", side_effect=lambda item, qty, uom, child, row: {"item_code": item, "qty": qty, "uom": uom, "stock_uom": uom, "conversion_factor": 1, "bom_no": child}), \
			patch.object(dri, "_get_or_create_submitted_bom", side_effect=fake_bom):
			dri._create_bom_hierarchy(design_item, parsed, source_to_item)

		self.assertEqual(created_for, ["SF-PANEL-1", "SF-PANEL-2", "ITEM-MAIN", "FG-001"])
		self.assertEqual(captured_rows["SF-PANEL-1"][0]["item_code"], "RM-SHEET-1MM")
		self.assertAlmostEqual(captured_rows["SF-PANEL-1"][0]["qty"], 2.0957112)
		self.assertEqual(
			captured_scrap_rows["SF-PANEL-1"],
			[
				{
					"item_code": "RM-SHEET-1MM",
					"stock_qty": 1,
					"stock_uom": "Kg",
					"uom": "Kg",
					"rate": 0,
					"base_rate": 0,
					"amount": 0,
					"base_amount": 0,
				}
			],
		)
		self.assertEqual(captured_rows["ITEM-MAIN"][0]["item_code"], "SF-PANEL-1")
		self.assertEqual(captured_rows["ITEM-MAIN"][0]["bom_no"], "BOM-SF-PANEL-1")

	def test_bom_scrap_rows_are_normalized_to_item_stock_uom(self):
		with patch.object(dri.frappe, "db", SimpleNamespace(get_value=lambda *args, **kwargs: "Kg")):
			scrap_row = dri._make_bom_scrap_row({"item_code": "RM-SHEET-1MM", "stock_qty": 1})

		self.assertEqual(scrap_row["stock_uom"], "Kg")
		self.assertEqual(scrap_row["uom"], "Kg")
		self.assertEqual(scrap_row["rate"], 0)
		self.assertEqual(scrap_row["base_rate"], 0)
		self.assertEqual(scrap_row["amount"], 0)
		self.assertEqual(scrap_row["base_amount"], 0)

	def test_sheet_rows_do_not_blindly_reuse_existing_default_bom(self):
		design_item = SimpleNamespace(item_code="SRC-001", new_item_code="FG-001", company="Test Company")
		parsed = {
			"assemblies": [
				{
					"source_part_no": "MAIN",
					"qty_in_fg": 1,
					"uom": "Nos",
					"components": [
						{
							"source_part_no": "PANEL-1",
							"part_name": "Front Panel",
							"row_type": "Sheet",
							"sheet_metal_thickness": "1",
							"bounding_box_length": 1410,
							"bounding_box_width": 185.79,
							"qty": 2,
							"uom": "Kg",
							"raw_material_item_code": "RM-SHEET-1MM",
							"raw_material_density": 8,
							"source_row": 2,
						},
					],
				}
			]
		}
		created_for = []

		def fake_bom(item_code, company, quantity, rows, is_default=0, scrap_rows=None):
			created_for.append((item_code, rows[0]["qty"]))
			return f"BOM-{item_code}-NEW", False

		source_to_item = {"MAIN": "ITEM-MAIN", "PANEL-1": "SF-PANEL-1"}
		with patch.object(dri, "_get_default_bom", return_value="OLD-DEFAULT-BOM"), \
			patch.object(dri.frappe, "db", SimpleNamespace(get_value=lambda *args, **kwargs: "Kg")), \
			patch.object(dri, "_make_bom_row", side_effect=lambda item, qty, uom, child, row: {"item_code": item, "qty": qty, "uom": uom, "stock_uom": uom, "conversion_factor": 1, "bom_no": child}), \
			patch.object(dri, "_get_or_create_submitted_bom", side_effect=fake_bom):
			dri._create_bom_hierarchy(design_item, parsed, source_to_item)

		self.assertEqual(created_for[0][0], "SF-PANEL-1")
		self.assertAlmostEqual(created_for[0][1], 2.0957112)

	def test_expected_sheet_raw_material_totals_include_parent_multipliers(self):
		parsed = {
			"assemblies": [
				{
					"source_part_no": "MAIN",
					"qty_in_fg": 1,
					"components": [
						{
							"source_part_no": "TOP",
							"row_type": "Sheet",
							"bounding_box_length": 100,
							"bounding_box_width": 100,
							"sheet_metal_thickness": 1,
							"raw_material_density": 8,
							"raw_material_item_code": "RM-SHEET",
							"qty": 2,
						},
						{"source_part_no": "MID", "qty": 5},
					],
				},
				{
					"source_part_no": "MID",
					"qty_in_fg": 1,
					"components": [
						{
							"source_part_no": "MID-PANEL",
							"row_type": "Sheet",
							"bounding_box_length": 200,
							"bounding_box_width": 100,
							"sheet_metal_thickness": 1,
							"raw_material_density": 8,
							"raw_material_item_code": "RM-SHEET",
							"qty": 3,
						},
					],
				},
			],
			"main_components": [],
		}

		totals = dri._get_expected_sheet_raw_material_totals(parsed)

		self.assertAlmostEqual(totals["RM-SHEET"], 2.56)

	def test_generated_sheet_bom_totals_reject_stale_child_bom_quantities(self):
		parsed = {
			"assemblies": [
				{
					"source_part_no": "MAIN",
					"qty_in_fg": 1,
					"components": [
						{
							"source_part_no": "TOP",
							"row_type": "Sheet",
							"bounding_box_length": 100,
							"bounding_box_width": 100,
							"sheet_metal_thickness": 1,
							"raw_material_density": 8,
							"raw_material_item_code": "RM-SHEET",
							"qty": 1,
							"source_row": 2,
						},
					],
				},
			],
			"main_components": [],
		}

		with patch.object(dri, "_get_expected_exploded_rows_from_bom", return_value=[{"item_code": "RM-SHEET", "stock_qty": 0.16}]), \
			patch.object(dri, "_", lambda message: message), \
			patch.object(dri.frappe, "throw", side_effect=Exception("mismatch")):
			with self.assertRaises(Exception):
				dri._validate_generated_sheet_bom_totals("BOM-FG-001", parsed)

	def test_sheet_bom_validation_ignores_target_rm_from_non_sheet_default_boms(self):
		parsed = {
			"assemblies": [
				{
					"source_key": "row:1",
					"source_part_no": "LEG ASM",
					"qty_in_fg": 4,
					"components": [
						{
							"source_key": "row:2",
							"source_part_no": "TOP FIXING PANEL",
							"row_type": "Sheet",
							"bounding_box_length": 925,
							"bounding_box_width": 56.99,
							"sheet_metal_thickness": 1,
							"raw_material_density": 8.5,
							"raw_material_item_code": "RM-SHEET",
							"qty": 1,
							"source_row": 2,
						},
						{
							"source_key": "row:3",
							"source_part_no": "NYLON-BUSH",
							"qty": 1,
							"source_row": 3,
						},
					],
				},
			],
			"main_components": [],
		}
		child_bom = SimpleNamespace(
			items=[SimpleNamespace(item_code="RM-SHEET", stock_qty=0.448083875, bom_no=None)]
		)

		multilevel_rows = [{"item_code": "RM-SHEET", "stock_qty": 0.502483875}]
		with patch.object(dri.frappe, "get_doc", return_value=child_bom), \
			patch.object(dri.frappe, "db", SimpleNamespace(get_value=Mock(return_value="Kg"))), \
			patch.object(dri, "_get_expected_exploded_rows_from_bom", return_value=multilevel_rows) as exploded_rows:
			dri._validate_generated_sheet_bom_totals(
				"BOM-FG-001",
				parsed,
				{"row:2": "BOM-PRT-001"},
			)

		self.assertEqual(exploded_rows.call_count, 2)
		self.assertTrue(exploded_rows.call_args_list[0].kwargs.get("bom_overrides"))

	def test_update_bom_raw_material_row_sets_per_unit_quantities(self):
		row = SimpleNamespace(name="bom-item-row", conversion_factor=2, rate=10, base_rate=12)

		set_value = Mock()
		with patch.object(dri.frappe, "db", SimpleNamespace(set_value=set_value)):
			dri._update_bom_raw_material_row(row, 4.5)

		set_value.assert_called_once_with(
			"BOM Item",
			"bom-item-row",
			{
				"qty": 2.25,
				"stock_qty": 4.5,
				"qty_consumed_per_unit": 4.5,
				"amount": 45.0,
				"base_amount": 54.0,
			},
			update_modified=False,
		)

	def test_clean_text_extracts_markdown_link_label(self):
		self.assertEqual(
			dri._clean_text("[**P-SY-SA-0001-SQ-2-40-40-810**](http://site2.local/item)"),
			"P-SY-SA-0001-SQ-2-40-40-810",
		)

	def test_bom_file_url_candidates_include_encoded_and_decoded_names(self):
		candidates = dri._get_bom_file_url_candidates("/private/files/FOURE BURNER-csv (1)241cc0.csv")

		self.assertIn("/private/files/FOURE BURNER-csv (1)241cc0.csv", candidates)
		self.assertIn("/private/files/FOURE%20BURNER-csv%20%281%29241cc0.csv", candidates)

	def test_bom_file_path_candidates_use_site_private_folder(self):
		with patch.object(dri.frappe, "get_site_path", side_effect=lambda path: f"/site/{path}"):
			candidates = dri._get_bom_file_path_candidates("/private/files/FOURE%20BURNER-csv%20%281%29241cc0.csv")

		self.assertIn("/site/private/files/FOURE BURNER-csv (1)241cc0.csv", candidates)

	def test_find_bom_file_by_name_checks_private_and_public_files(self):
		with tempfile.TemporaryDirectory() as tmpdir:
			private_files = os.path.join(tmpdir, "private", "files")
			public_files = os.path.join(tmpdir, "public", "files")
			os.makedirs(private_files)
			os.makedirs(public_files)
			expected_path = os.path.join(private_files, "FOURE BURNER-csv (1)241cc0.csv")
			with open(expected_path, "w", encoding="utf-8") as handle:
				handle.write("x")

			with patch.object(dri.frappe, "get_site_path", side_effect=lambda path: os.path.join(tmpdir, path)):
				self.assertEqual(
					dri._find_bom_file_by_name("/private/files/FOURE%20BURNER-csv%20%281%29241cc0.csv"),
					expected_path,
				)

	def test_final_fg_bom_signature_links_to_design_item_code(self):
		row = dri._bom_signature([{"item_code": "FG-001", "qty": 1, "uom": "Nos", "bom_no": "BOM-SA"}])

		self.assertEqual(row, [("FG-001", 1.0, "Nos", "BOM-SA")])

	def make_sales_order_update_fixture(self, status="Nesting"):
		design_doc = SimpleNamespace(
			name="DES-IT-000001",
			item_code="CUSTOM-ITEM",
			design_status=status,
			new_item_code="FG-001",
			design_request="DR-001",
			custom_sales_order="SO-001",
			sku_generated=1,
			item_created=1,
			current_stage=status,
			new_item_name="Design Final Name",
			save=Mock(),
		)
		item_doc = SimpleNamespace(
			name="FG-001",
			item_code="FG-001",
			item_name="Finished Item",
			description="Finished Item Desc",
			stock_uom="Nos",
			gst_hsn_code="1234",
			disabled=0,
		)
		so_item_doc = SimpleNamespace(
			name="so-item-1",
			parent="SO-001",
			item_code="CUSTOM-ITEM",
			qty=5,
			uom="Box",
			stock_uom="Nos",
			conversion_factor=4,
			stock_qty=20,
			rate=125,
			price_list_rate=150,
			discount_percentage=10,
			discount_amount=12.5,
			warehouse="Finished Goods - TC",
			item_tax_rate='{"GST 18%": 18}',
		)
		child_row = SimpleNamespace(
			name="child-row-1",
			design_request_item="DES-IT-000001",
			so_detail="so-item-1",
		)
		design_request = SimpleNamespace(
			name="DR-001",
			sales_order="SO-001",
			docstatus=0,
			items=[child_row],
		)
		sales_order = SimpleNamespace(
			name="SO-001",
			docstatus=1,
			status="To Deliver and Bill",
			items=[so_item_doc],
			flags=SimpleNamespace(),
			save=Mock(),
		)
		docs = {
			("Design Request Item", "DES-IT-000001"): design_doc,
			("Item", "FG-001"): item_doc,
			("Design Request", "DR-001"): design_request,
			("Sales Order", "SO-001"): sales_order,
		}
		set_value = Mock()
		db = SimpleNamespace(
			sql=Mock(return_value=[("DES-IT-000001",)]),
			set_value=set_value,
		)
		frappe = SimpleNamespace(
			get_doc=lambda doctype, name: docs[(doctype, name)],
			DoesNotExistError=KeyError,
			db=db,
			throw=Mock(side_effect=Exception("blocked")),
		)
		return frappe, docs, set_value

	def test_update_sales_order_item_from_design_preserves_order_details(self):
		frappe, docs, set_value = self.make_sales_order_update_fixture()
		design_doc = docs[("Design Request Item", "DES-IT-000001")]
		item = docs[("Item", "FG-001")]
		so_item = docs[("Sales Order", "SO-001")].items[0]
		sales_order = docs[("Sales Order", "SO-001")]

		with patch.object(dri, "frappe", frappe), patch.object(dri, "_get_item_conversion_factor", return_value=6):
			result = dri.update_sales_order_item_from_design.__wrapped__("DES-IT-000001")

		self.assertEqual(result["sales_order"], "SO-001")
		self.assertEqual(result["sales_order_item"], "so-item-1")
		self.assertEqual(result["old_item_code"], "CUSTOM-ITEM")
		self.assertEqual(result["new_item_code"], "FG-001")
		self.assertEqual(so_item.item_code, item.name)
		self.assertEqual(so_item.item_name, "Design Final Name")
		self.assertEqual(so_item.description, "Finished Item Desc")
		self.assertEqual(so_item.qty, 5)
		self.assertEqual(so_item.uom, "Box")
		self.assertEqual(so_item.stock_uom, "Nos")
		self.assertEqual(so_item.conversion_factor, 6)
		self.assertEqual(so_item.stock_qty, 30)
		self.assertEqual(so_item.rate, 125)
		self.assertEqual(so_item.price_list_rate, 150)
		self.assertEqual(so_item.discount_percentage, 10)
		self.assertEqual(so_item.discount_amount, 12.5)
		self.assertEqual(so_item.warehouse, "Finished Goods - TC")
		self.assertEqual(so_item.item_tax_rate, '{"GST 18%": 18}')
		self.assertEqual(so_item.gst_hsn_code, "1234")
		sales_order.save.assert_called_once_with(ignore_permissions=True)
		self.assertTrue(sales_order.flags.ignore_validate_update_after_submit)
		set_value.assert_called_once_with(
			"Design Request Item Child",
			"child-row-1",
			{
				"new_item_code": "FG-001",
				"new_item_name": "Design Final Name",
				"design_status": "SO Updated",
				"current_stage": "SO Updated",
				"sku_generated": 1,
				"item_created": 1,
			},
			update_modified=False,
		)
		self.assertEqual(design_doc.design_status, "SO Updated")
		self.assertEqual(design_doc.current_stage, "SO Updated")
		design_doc.save.assert_called_once_with(ignore_permissions=True)

	def test_update_sales_order_item_from_design_after_status_was_saved(self):
		frappe, docs, _ = self.make_sales_order_update_fixture(status="SO Updated")
		so_item = docs[("Sales Order", "SO-001")].items[0]

		with patch.object(dri, "frappe", frappe), patch.object(dri, "_get_item_conversion_factor", return_value=6):
			result = dri.update_sales_order_item_from_design.__wrapped__("DES-IT-000001")

		self.assertFalse(result["already_updated"])
		self.assertEqual(so_item.item_code, "FG-001")
		self.assertEqual(so_item.item_name, "Design Final Name")


	def test_update_sales_order_item_from_design_rejects_missing_new_item_code(self):
		frappe, docs, _ = self.make_sales_order_update_fixture()
		docs[("Design Request Item", "DES-IT-000001")].new_item_code = ""

		with patch.object(dri, "frappe", frappe):
			with self.assertRaises(Exception):
				dri.update_sales_order_item_from_design.__wrapped__("DES-IT-000001")

	def test_update_sales_order_item_from_design_rejects_unknown_new_item_code(self):
		frappe, docs, _ = self.make_sales_order_update_fixture()
		docs[("Design Request Item", "DES-IT-000001")].new_item_code = "MISSING-ITEM"

		with patch.object(dri, "frappe", frappe):
			with self.assertRaises(Exception):
				dri.update_sales_order_item_from_design.__wrapped__("DES-IT-000001")

	def test_update_sales_order_item_from_design_rejects_missing_sales_order_row(self):
		frappe, docs, _ = self.make_sales_order_update_fixture()
		docs[("Sales Order", "SO-001")].items = []

		with patch.object(dri, "frappe", frappe), patch.object(dri, "_get_item_conversion_factor", return_value=6):
			with self.assertRaises(Exception):
				dri.update_sales_order_item_from_design.__wrapped__("DES-IT-000001")

		docs[("Sales Order", "SO-001")].save.assert_not_called()

	def test_update_sales_order_item_from_design_rejects_cancelled_sales_order(self):
		frappe, docs, _ = self.make_sales_order_update_fixture()
		docs[("Sales Order", "SO-001")].docstatus = 2

		with patch.object(dri, "frappe", frappe):
			with self.assertRaises(Exception):
				dri.update_sales_order_item_from_design.__wrapped__("DES-IT-000001")

		docs[("Sales Order", "SO-001")].save.assert_not_called()

	def test_update_sales_order_item_from_design_duplicate_is_idempotent(self):
		frappe, docs, set_value = self.make_sales_order_update_fixture(status="SO Updated")
		so_item = docs[("Sales Order", "SO-001")].items[0]
		so_item.item_code = "FG-001"
		so_item.item_name = "Design Final Name"
		so_item.description = "Finished Item Desc"
		so_item.stock_uom = "Nos"
		so_item.conversion_factor = 6
		so_item.stock_qty = 30
		so_item.gst_hsn_code = "1234"
		design_doc = docs[("Design Request Item", "DES-IT-000001")]
		child_row = docs[("Design Request", "DR-001")].items[0]
		child_row.new_item_code = "FG-001"
		child_row.new_item_name = "Design Final Name"
		child_row.design_status = "SO Updated"
		child_row.current_stage = "SO Updated"
		child_row.sku_generated = 1
		child_row.item_created = 1

		with patch.object(dri, "frappe", frappe):
			result = dri.update_sales_order_item_from_design.__wrapped__("DES-IT-000001")

		self.assertTrue(result["already_updated"])
		docs[("Sales Order", "SO-001")].save.assert_not_called()
		design_doc.save.assert_not_called()
		set_value.assert_not_called()

	def test_update_sales_order_item_from_design_rejects_wrong_sales_order_link(self):
		frappe, docs, _ = self.make_sales_order_update_fixture()
		docs[("Design Request", "DR-001")].sales_order = "SO-002"

		with patch.object(dri, "frappe", frappe):
			with self.assertRaises(Exception):
				dri.update_sales_order_item_from_design.__wrapped__("DES-IT-000001")

		docs[("Sales Order", "SO-001")].save.assert_not_called()

	def test_update_sales_order_item_from_design_requires_nesting_status(self):
		frappe, docs, _ = self.make_sales_order_update_fixture(status="BOM")

		with patch.object(dri, "frappe", frappe):
			with self.assertRaises(Exception):
				dri.update_sales_order_item_from_design.__wrapped__("DES-IT-000001")

		docs[("Sales Order", "SO-001")].save.assert_not_called()
