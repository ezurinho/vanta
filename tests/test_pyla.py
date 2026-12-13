"""The strict .pyla model and the console editor, all headless."""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace

from vanta.__main__ import _playstyle_path
from vanta.core.projectiles import DodgeConfig, ProjectileConfig
from vanta.core.pyla import (
    PylaDocument,
    PylaError,
    apply_dodge_config,
    discover,
    parse_file,
    parse_text,
    resolve,
    save_document,
    set_field,
)
from vanta.core.sandbox import PlaystyleError, load
from vanta.pyla import main as pyla_main


def header(playstyle_id="mine", **changes):
    value = {
        "schema": "vanta.pyla",
        "schema_version": 1,
        "id": playstyle_id,
        "name": "Mine",
        "description": "A test playstyle.",
        "author": "ezurinho",
        "date": "2026-12-07",
        "brawlers": ["all"],
        "gamemodes": ["all"],
        "parameters": {
            "aggression": 1.25,
            "dodge": {
                "max_reaction_ms": 320.0,
                "distance_margin": 0.012,
                "threat_priority": "soonest",
                "cooldown_ms": 250.0,
            },
        },
    }
    value.update(changes)
    return value


def text(playstyle_id="mine", body="movement = (1.0, 0.0)\n", **changes):
    line = json.dumps(header(playstyle_id, **changes), separators=(",", ":"))
    return line + "\n\n" + body


class PylaFormatTest(unittest.TestCase):
    def write(self, folder, name, source):
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(source)
        return path

    def test_a_valid_document_loads_and_applies_dodge_parameters(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "mine.pyla", text())
            document = parse_file(path)
            song = load(path)
        self.assertEqual(document.id, "mine")
        self.assertEqual(song.playstyle_id, "mine")
        self.assertEqual(song.parameters["aggression"], 1.25)
        configured = apply_dodge_config(document, ProjectileConfig())
        self.assertEqual(configured.dodge.max_reaction_ms, 320.0)
        self.assertEqual(configured.dodge.distance_margin, 0.012)
        self.assertEqual(configured.dodge.threat_priority, "soonest")
        self.assertEqual(configured.dodge.cooldown_ms, 250.0)

    def test_a_legacy_file_preserves_the_loaded_engine_config(self):
        base = replace(
            ProjectileConfig(),
            dodge=replace(DodgeConfig(), threat_priority="closest",
                          cooldown_ms=999.0, clearance=0.02),
        )
        document = parse_file(os.path.join("playstyles", "universal.pyla"))
        configured = apply_dodge_config(document, base)
        self.assertEqual(configured.dodge.threat_priority, "closest")
        self.assertEqual(configured.dodge.cooldown_ms, 999.0)
        self.assertEqual(configured.dodge.clearance, 0.02)
        self.assertEqual(configured.tracker, base.tracker)

    def test_a_missing_name_names_the_field_and_line(self):
        with tempfile.TemporaryDirectory() as folder:
            raw = header()
            del raw["name"]
            path = self.write(folder, "missing.pyla", json.dumps(raw) + "\n\n"
                              + "movement = (0.0, 0.0)\n")
            with self.assertRaises(PylaError) as caught:
                parse_file(path)
        self.assertEqual(caught.exception.field, "name")
        self.assertEqual(caught.exception.line, 1)
        self.assertIn("expected", str(caught.exception))

    def test_a_number_default_outside_its_control_range_is_rejected(self):
        # The UI range clamps an out-of-range value, so the default would not
        # be the number the header names. Bounds are inclusive.
        cases = [
            ({"key": "reach", "type": "number", "default": 2.0, "min": 3.0},
             ">= min", False),
            ({"key": "reach", "type": "number", "default": 9.0, "max": 8.0},
             "<= max", False),
            ({"key": "reach", "type": "number", "default": 3.0, "min": 3.0,
              "max": 8.0}, "", True),
        ]
        for option, expected, valid in cases:
            with self.subTest(expected=expected, valid=valid), \
                    tempfile.TemporaryDirectory() as folder:
                path = self.write(folder, "range.pyla", text(options=[option]))
                if valid:
                    self.assertEqual(parse_file(path).options[0]["default"], 3.0)
                    continue
                with self.assertRaises(PylaError) as caught:
                    parse_file(path)
                self.assertEqual(caught.exception.field, "options[0].default")
                self.assertIn(expected, str(caught.exception))

    def test_a_wrong_brawlers_type_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "wrong.pyla",
                              text(brawlers="all"))
            with self.assertRaises(PylaError) as caught:
                parse_file(path)
        self.assertEqual(caught.exception.field, "brawlers")
        self.assertIn("list", str(caught.exception))

    def test_an_unknown_schema_version_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "future.pyla",
                              text(schema_version=2))
            with self.assertRaises(PylaError) as caught:
                parse_file(path)
        self.assertEqual(caught.exception.field, "schema_version")
        self.assertIn("version 1", str(caught.exception))

    def test_a_boolean_schema_version_is_not_an_integer_version(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "bool.pyla", text(schema_version=True))
            with self.assertRaises(PylaError) as caught:
                parse_file(path)
        self.assertEqual(caught.exception.field, "schema_version")

    def test_explicit_nulls_are_not_mistaken_for_missing_fields(self):
        cases = [
            ({"parameters": None}, "parameters"),
            ({"parameters": {"dodge": None}}, "parameters.dodge"),
            ({"options": None}, "options"),
        ]
        for changes, field in cases:
            with self.subTest(field=field), tempfile.TemporaryDirectory() as folder:
                path = self.write(folder, "null.pyla", text(**changes))
                with self.assertRaises(PylaError) as caught:
                    parse_file(path)
                self.assertEqual(caught.exception.field, field)

    def test_an_impossible_calendar_date_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "date.pyla", text(date="2026-99-99"))
            with self.assertRaises(PylaError) as caught:
                parse_file(path)
        self.assertEqual(caught.exception.field, "date")

    def test_an_unknown_api_version_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "api.pyla", text(pyla="9.9"))
            with self.assertRaises(PylaError) as caught:
                parse_file(path)
        self.assertEqual(caught.exception.field, "pyla")

    def test_unknown_top_level_field_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "unknown.pyla",
                              text(surprise="value"))
            with self.assertRaises(PylaError) as caught:
                parse_file(path)
        self.assertEqual(caught.exception.field, "surprise")

    def test_duplicate_ids_are_rejected_across_the_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            self.write(folder, "one.pyla", text("same", name="One"))
            self.write(folder, "two.pyla", text("same", name="Two"))
            with self.assertRaises(PylaError) as caught:
                discover(folder)
        self.assertEqual(caught.exception.field, "id")
        self.assertIn("unique", str(caught.exception))

    def test_an_id_resolves_to_its_file_in_the_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            self.write(folder, "mine.pyla", text())
            document = resolve("mine", folder)
        self.assertEqual(document.id, "mine")
        self.assertEqual(document.name, "Mine")

    def test_canonical_export_imports_identically(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "mine.pyla", text())
            first = parse_file(path)
            first_text = first.canonical()
            second = parse_text(first_text, path)
        self.assertEqual(second.canonical(), first_text)
        self.assertEqual(second.id, first.id)
        self.assertEqual(second.parameters, first.parameters)

    def test_validation_does_not_execute_the_body(self):
        # A runtime error would fail if validate executed; it must only parse.
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "safe.pyla",
                              text(body="movement = (1 / 0, 0.0)\n"))
            document = parse_file(path)
        self.assertEqual(document.body.strip(), "movement = (1 / 0, 0.0)")

    def test_editor_field_edit_validates_before_writing(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "mine.pyla", text())
            document = parse_file(path)
            changed = set_field(document, "dodge.threat_priority", "closest")
            written = save_document(path, changed)
            reread = parse_file(path)
        self.assertEqual(reread.parameters["dodge"]["threat_priority"],
                         "closest")
        self.assertEqual(written.canonical(), reread.canonical())

    def test_a_write_cannot_shadow_a_bundled_playstyle_id(self):
        with tempfile.TemporaryDirectory() as folder:
            document = PylaDocument(
                id="universal", name="Shadow",
                body="movement = (0.0, 0.0)\n",
            )
            with self.assertRaises(PylaError) as caught:
                save_document(os.path.join(folder, "universal.pyla"), document)
            self.assertEqual(caught.exception.field, "id")
            self.assertIn("unique", str(caught.exception))

    def test_an_invalid_edit_is_rejected_before_it_can_be_written(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "mine.pyla", text())
            document = parse_file(path)
            with open(path, encoding="utf-8") as handle:
                before = handle.read()
            with self.assertRaises(PylaError):
                set_field(document, "dodge.threat_priority", "not-a-priority")
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), before)

    def test_a_legacy_headerless_file_still_loads(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "plain.pyla", "movement = (1.0, 0.0)\n")
            song = load(path)
        self.assertEqual(song.name, "unnamed")
        self.assertEqual(song.playstyle_id, "plain")

    def test_parse_text_accepts_a_headerless_body_without_a_filename(self):
        document = parse_text("movement = (1.0, 0.0)\n")
        self.assertEqual(document.id, "playstyle")
        self.assertEqual(document.name, "unnamed")

    def test_an_unsafe_body_is_a_playstyle_error_with_a_field(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "unsafe.pyla",
                              text(body="import os\nmovement = (0.0, 0.0)\n"))
            with self.assertRaises(PlaystyleError) as caught:
                load(path)
        self.assertIn("code", str(caught.exception))
        self.assertIn("imports are not allowed", str(caught.exception))

    def test_an_unsafe_statement_reports_its_own_line(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(
                folder, "unsafe.pyla",
                text(body="movement = (0.0, 0.0)\nimport os\n"))
            with self.assertRaises(PylaError) as caught:
                parse_file(path)
        self.assertEqual(caught.exception.line, 4)

    def test_negative_dodge_values_are_rejected_with_their_field(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "negative.pyla", text(parameters={
                "dodge": {"cooldown_ms": -1.0},
            }))
            with self.assertRaises(PylaError) as caught:
                parse_file(path)
        self.assertEqual(caught.exception.field, "parameters.dodge.cooldown_ms")

    def test_an_invalid_priority_names_the_priority_field(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "priority.pyla", text(parameters={
                "dodge": {"threat_priority": "nope"},
            }))
            with self.assertRaises(PylaError) as caught:
                parse_file(path)
        self.assertEqual(caught.exception.field,
                         "parameters.dodge.threat_priority")

    def test_a_syntax_error_reports_the_body_line(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, "syntax.pyla",
                              text(body="movement = (\n"))
            with self.assertRaises(PylaError) as caught:
                parse_file(path)
        self.assertEqual(caught.exception.field, "code")
        self.assertEqual(caught.exception.line, 3)


class PylaCliTest(unittest.TestCase):
    def call(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = pyla_main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_list_shows_id_name_brawler_and_author(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "mine.pyla")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text())
            code, out, _err = self.call(["list", "--dir", folder])
        self.assertEqual(code, 0)
        self.assertIn("mine", out)
        self.assertIn("Mine", out)
        self.assertIn("all", out)
        self.assertIn("ezurinho", out)

    def test_create_duplicate_edit_and_export(self):
        with tempfile.TemporaryDirectory() as folder:
            template = os.path.join(folder, "template.pyla")
            with open(template, "w", encoding="utf-8") as handle:
                handle.write(text("template", name="Template"))
            code, out, err = self.call([
                "create", "--dir", folder, "--id", "mine", "--name", "Mine",
                "--from", template,
            ])
            self.assertEqual(code, 0, err)
            self.assertTrue(os.path.isfile(os.path.join(folder, "mine.pyla")))
            code, out, err = self.call([
                "duplicate", "--dir", folder, "mine", "--as", "copy",
            ])
            self.assertEqual(code, 0, err)
            code, out, err = self.call([
                "edit", "--dir", folder, "copy",
                "--set", "aggression=1.4",
                "--set", "dodge.threat_priority=closest",
            ])
            self.assertEqual(code, 0, err)
            copy = parse_file(os.path.join(folder, "copy.pyla"))
            self.assertEqual(copy.parameters["aggression"], 1.4)
            self.assertEqual(copy.parameters["dodge"]["threat_priority"],
                             "closest")
            target = os.path.join(folder, "exported.pyla")
            code, out, err = self.call([
                "export", "--dir", folder, "--out", target,
                "--template", template, "--id", "exported",
            ])
            self.assertEqual(code, 0, err)
            exported = parse_file(target)
            self.assertEqual(exported.parameters["dodge"]["threat_priority"],
                             DodgeConfig().threat_priority)

    def test_invalid_create_does_not_leave_a_half_written_file(self):
        with tempfile.TemporaryDirectory() as folder:
            code, _out, err = self.call([
                "create", "--dir", folder, "--id", "bad id", "--name", "Bad",
            ])
            self.assertEqual(code, 2)
            self.assertIn("id", err)
            self.assertEqual([n for n in os.listdir(folder) if n.endswith(".pyla")],
                             [])

    def test_create_rejects_a_duplicate_id_from_another_filename(self):
        with tempfile.TemporaryDirectory() as folder:
            sibling = os.path.join(folder, "different_name.pyla")
            with open(sibling, "w", encoding="utf-8") as handle:
                handle.write(text("same", name="Sibling"))
            code, _out, err = self.call([
                "create", "--dir", folder, "--id", "same", "--name", "New",
            ])
            self.assertEqual(code, 2)
            self.assertIn("unique", err)
            self.assertFalse(os.path.exists(os.path.join(folder, "same.pyla")))

    def test_export_import_export_is_byte_identical(self):
        with tempfile.TemporaryDirectory() as folder:
            first_dir = os.path.join(folder, "first")
            second_dir = os.path.join(folder, "second")
            os.makedirs(first_dir)
            os.makedirs(second_dir)
            first = os.path.join(first_dir, "first.pyla")
            second = os.path.join(second_dir, "first.pyla")
            code, _out, err = self.call(["export", "--dir", first_dir,
                                         "--out", first, "--id", "first"])
            self.assertEqual(code, 0, err)
            code, _out, err = self.call(["export", "--dir", second_dir,
                                         "--out", second, "--template", first,
                                         "--id", "first"])
            self.assertEqual(code, 0, err)
            with open(first, "rb") as left, open(second, "rb") as right:
                self.assertEqual(left.read(), right.read())

    def test_validate_names_the_option_controls(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "controls.pyla")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text(options=[
                    {"key": "reach", "type": "number", "default": 2.0,
                     "min": 1.0, "max": 3.0},
                    {"key": "zap", "type": "toggle", "default": True},
                ]))
            code, out, err = self.call(["validate", path])
        self.assertEqual(code, 0, err)
        self.assertIn("2 options: reach, zap", out)

    def test_validate_cli_does_not_execute_the_body(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "runtime.pyla")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text(body="movement = (1 / 0, 0.0)\n"))
            code, out, err = self.call(["validate", path])
        self.assertEqual(code, 0, err)
        self.assertIn("ok mine", out)

    def test_the_main_cli_resolves_a_playstyle_id_from_the_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "mine.pyla")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text())
            previous = os.environ.get("VANTA_PLAYSTYLE_DIR")
            os.environ["VANTA_PLAYSTYLE_DIR"] = folder
            try:
                resolved = _playstyle_path("mine", None)
            finally:
                if previous is None:
                    os.environ.pop("VANTA_PLAYSTYLE_DIR", None)
                else:
                    os.environ["VANTA_PLAYSTYLE_DIR"] = previous
        self.assertEqual(os.path.abspath(path), resolved)


class PylaPipelineTest(unittest.TestCase):
    def test_session_uses_the_loaded_playstyle_parameters(self):
        from vanta.core import session
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "mine.pyla")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text(body="movement = (0.0, 0.0)\n"))
            song, _detector, bot = session.build("gem_grab", path)
        self.assertEqual(song.playstyle_id, "mine")
        self.assertEqual(bot.dodge_report.config.threat_priority, "soonest")
        self.assertEqual(bot.dodge_report.config.cooldown_ms, 250.0)
        self.assertEqual(bot.options["aggression"], 1.25)


if __name__ == "__main__":
    unittest.main()
