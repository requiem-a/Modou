from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from examples.verification_flow import verify_delivery_audit


class DeliveryAuditTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix=".delivery-audit-", dir=Path.cwd())
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.relative_root = self.root.relative_to(Path.cwd()).as_posix()
        self.artifact_path = self.root / "run.html"
        self.artifact_bytes = b"<!doctype html><html><body></body></html>"
        self.artifact_path.write_bytes(self.artifact_bytes)
        self.ARTIFACT = {"path": f"{self.relative_root}/run.html", "format": "html",
                         "bytes_written": len(self.artifact_bytes)}

    def note(self, payload):
        return {"type": "note", "msg": json.dumps(payload)}

    def check(self, events, artifact=None):
        return verify_delivery_audit(events, self.ARTIFACT if artifact is None else artifact,
                                     provenance="auto")

    def good(self):
        return self.note({"source": "auto", "artifact": dict(self.ARTIFACT)})

    def test_valid_delivery_note_allows_unknown_metadata(self):
        event = self.good()
        payload = json.loads(event["msg"])
        payload.update({"trace_id": "secondary-18",
                       "metadata": {"review": "complete"}})
        first = self.note(payload)
        payload.update({"trace_id": "secondary-19",
                       "metadata": {"review": "rechecked", "attempt": 2}})
        events = [first, self.note(payload)]
        before = deepcopy(events)
        self.assertEqual(self.check(events), {"passed": True, "reasons": []})
        self.assertEqual(events, before)

    def test_latest_valid_note_artifact_must_match_audit_artifact(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        payload = {"source": "auto", "artifact": {
            "path": f"{self.relative_root}/alternate.html",
            "format": "html", "bytes_written": len(self.artifact_bytes)}}
        events = [self.good(), self.note(payload)]
        before = deepcopy(events)
        result = self.check(events)
        self.assertFalse(result["passed"])
        self.assertIn("artifact mismatch", result["reasons"])
        self.assertEqual(events, before)
        recovered = events + [self.good()]
        recovered_before = deepcopy(recovered)
        self.assertEqual(self.check(iter(recovered)), {"passed": True, "reasons": []})
        self.assertEqual(recovered, recovered_before)
        self.assertEqual(events, before)
        for malformed, reason in (({"type": "note", "msg": "{"}, "note is not JSON"),
                                  (self.note([]), "note payload must be an object")):
            with self.subTest(reason=reason):
                history = events + [malformed, self.good()]
                history_before = deepcopy((history, self.ARTIFACT))
                self.assertEqual(self.check(iter(history)),
                                 {"passed": False, "reasons": [reason]})
                self.assertEqual((history, self.ARTIFACT), history_before)
        self.assertEqual(events, before)

    def test_latest_note_source_must_match_provenance(self):
        payload = {"source": "reviewer", "artifact": dict(self.ARTIFACT),
                   "trace_id": "secondary-20"}
        events = [self.good(), self.note(payload)]
        before = deepcopy(events)
        self.assertEqual(self.check(events), {"passed": False,
                                              "reasons": ["source mismatch"]})
        self.assertEqual(verify_delivery_audit(events, self.ARTIFACT,
                                              provenance="reviewer"),
                         {"passed": True, "reasons": []})
        self.assertEqual(events, before)
        recovered = events + [self.good()]
        recovered_before = deepcopy((recovered, self.ARTIFACT))
        self.assertEqual(self.check(iter(recovered)), {"passed": True, "reasons": []})
        self.assertEqual(verify_delivery_audit(recovered, self.ARTIFACT,
                                              provenance="reviewer"),
                         {"passed": False, "reasons": ["source mismatch"]})
        self.assertEqual((recovered, self.ARTIFACT), recovered_before)
        self.assertEqual(events, before)

    def test_source_comparison_failure_preserves_prior_errors(self):
        for error in (TypeError, ValueError, OSError, RuntimeError):
            class BrokenSource(str):
                def __ne__(self, other):
                    raise error("source comparison failed")

            for prior_errors in (False, True):
                with self.subTest(error=error.__name__, prior_errors=prior_errors):
                    events = ([{"type": "note", "msg": "{"}]
                              if prior_errors else []) + [self.good()]
                    before = deepcopy((events, self.ARTIFACT))
                    provenance = BrokenSource("auto")
                    reasons = (["note is not JSON"] if prior_errors else [])
                    self.assertEqual(verify_delivery_audit(
                        events, self.ARTIFACT, provenance=provenance),
                        {"passed": False, "reasons": reasons + ["invalid events"]})
                    self.assertEqual((events, self.ARTIFACT), before)
                    self.assertEqual(verify_delivery_audit(
                        events, self.ARTIFACT, provenance="auto"),
                        {"passed": not prior_errors, "reasons": reasons})

    def test_provenance_strip_failure_is_structured_and_input_safe(self):
        for error in (TypeError, ValueError, OSError, RuntimeError):
            with self.subTest(error=error.__name__):
                class BrokenProvenance(str):
                    def strip(self):
                        raise error("provenance validation failed")

                events = [self.good()]
                provenance = BrokenProvenance("auto")
                before = deepcopy((events, provenance))
                self.assertEqual(verify_delivery_audit(
                    events, self.ARTIFACT, provenance=provenance),
                    {"passed": False, "reasons": ["invalid provenance"]})
                self.assertEqual((events, provenance), before)

    def test_provenance_strip_must_return_nonempty_string(self):
        for stripped in (None, 0, False, [], {}, object(), "", "auto"):
            with self.subTest(stripped=repr(stripped)):
                class BrokenProvenance(str):
                    def strip(self):
                        return stripped

                events = [self.good()]
                provenance = BrokenProvenance("auto")
                before = deepcopy((events, provenance))
                expected = {"passed": stripped == "auto",
                            "reasons": [] if stripped == "auto"
                            else ["invalid provenance"]}
                self.assertEqual(verify_delivery_audit(
                    events, self.ARTIFACT, provenance=provenance), expected)
                self.assertEqual((events, provenance), before)

    def test_provenance_validation_and_comparison_failures_keep_reason_order(self):
        class BrokenProvenance(str):
            def strip(self):
                raise ValueError("invalid provenance object")

            def __ne__(self, other):
                raise RuntimeError("provenance comparison failed")

        events = [{"type": "note", "msg": "{"}, self.good()]
        provenance = BrokenProvenance("auto")
        before = deepcopy((events, provenance, self.ARTIFACT))
        self.assertEqual(verify_delivery_audit(
            events, self.ARTIFACT, provenance=provenance),
            {"passed": False,
             "reasons": ["invalid provenance", "note is not JSON",
                         "invalid events"]})
        self.assertEqual((events, provenance, self.ARTIFACT), before)

    def test_note_source_strip_failure_is_closed_without_fallback(self):
        for error in (TypeError, ValueError, OSError, RuntimeError):
            with self.subTest(error=error.__name__):
                class BrokenSource(str):
                    def strip(self):
                        raise error("note source validation failed")

                payload = {"source": BrokenSource("auto"),
                           "artifact": dict(self.ARTIFACT)}
                events = [self.good()]
                before = deepcopy(events)
                with patch("examples.verification_flow.json.loads",
                           return_value=payload):
                    self.assertEqual(self.check(events), {
                        "passed": False,
                        "reasons": ["invalid events",
                                      "missing delivery note"]})
                self.assertEqual(events, before)

    def test_note_source_comparison_failure_preserves_prior_errors(self):
        class BrokenSource(str):
            def __ne__(self, other):
                raise RuntimeError("note source comparison failed")

        payload = {"source": BrokenSource("auto"),
                   "artifact": dict(self.ARTIFACT)}
        events = [{"type": "note", "msg": "{"}, self.good()]
        before = deepcopy(events)

        def decode(raw, *args, **kwargs):
            if raw == "{":
                raise ValueError("malformed note")
            return payload

        with patch("examples.verification_flow.json.loads", side_effect=decode):
            self.assertEqual(verify_delivery_audit(
                events, self.ARTIFACT, provenance="auto"),
                {"passed": False,
                 "reasons": ["note is not JSON", "invalid events"]})
        self.assertEqual(events, before)

    def test_note_source_nonstring_values_have_stable_rejection(self):
        for source in (None, 0, False, [], {}, ["auto"]):
            with self.subTest(source=source):
                events = [self.good(), self.note({"source": source,
                                                  "artifact": dict(self.ARTIFACT)})]
                before = deepcopy(events)
                self.assertEqual(self.check(events), {
                    "passed": False,
                    "reasons": ["invalid note source", "source mismatch"]})
                self.assertEqual(events, before)

    def test_blank_or_missing_note_source_never_falls_back_to_valid_note(self):
        for fields in ({}, {"source": ""}, {"source": " \t\r\n"},
                       {"source": "\u3000\u00a0"}):
            with self.subTest(fields=fields):
                payload = dict(fields, artifact=dict(self.ARTIFACT))
                events = [self.good(), self.note(payload)]
                before = deepcopy((events, self.ARTIFACT))
                self.assertEqual(self.check(iter(events)), {
                    "passed": False,
                    "reasons": ["invalid note source", "source mismatch"]})
                recovered = events + [self.good()]
                recovered_before = deepcopy(recovered)
                self.assertEqual(self.check(iter(recovered)), {
                    "passed": False, "reasons": ["invalid note source"]})
                self.assertEqual((events, self.ARTIFACT), before)
                self.assertEqual(recovered, recovered_before)
        self.assertEqual(self.check([self.good()]), {"passed": True, "reasons": []})

    def test_note_source_strip_must_return_nonempty_string(self):
        for stripped in (None, 0, False, [], {}, object(), "", "auto"):
            with self.subTest(stripped=repr(stripped)):
                class BrokenSource(str):
                    def strip(self):
                        return stripped

                payload = {"source": BrokenSource("auto"),
                           "artifact": dict(self.ARTIFACT)}
                events = [self.good()]
                before = deepcopy(events)
                with patch("examples.verification_flow.json.loads",
                           return_value=payload):
                    expected = {"passed": stripped == "auto",
                                "reasons": [] if stripped == "auto"
                                else ["invalid note source"]}
                    self.assertEqual(self.check(events), expected)
                self.assertEqual(events, before)

    def test_note_source_strip_and_comparison_failures_keep_reason_order(self):
        class BrokenSource(str):
            def strip(self):
                return object()

            def __ne__(self, other):
                raise RuntimeError("note source comparison failed")

        payload = {"source": BrokenSource("auto"),
                   "artifact": dict(self.ARTIFACT)}
        events = [{"type": "note", "msg": "{"}, self.good()]
        before = deepcopy(events)

        def decode(raw, *args, **kwargs):
            if raw == "{":
                raise ValueError("malformed note")
            return payload

        with patch("examples.verification_flow.json.loads", side_effect=decode):
            self.assertEqual(self.check(events), {
                "passed": False,
                "reasons": ["note is not JSON",
                             "invalid note source", "invalid events"]})
        self.assertEqual(events, before)

    def test_artifact_field_access_failure_returns_structured_rejection(self):
        for error in (TypeError, ValueError, OSError, RuntimeError, KeyError):
            for method, field in (("get", "path"), ("get", "format"),
                                  ("get", "bytes_written"),
                                  ("index", "bytes_written")):
                with self.subTest(error=error.__name__, method=method, field=field):
                    class BrokenArtifact(dict):
                        def get(self, key, default=None):
                            if method == "get" and key == field:
                                raise error("artifact field unavailable")
                            return super().get(key, default)

                        def __getitem__(self, key):
                            if method == "index" and key == field:
                                raise error("artifact field unavailable")
                            return super().__getitem__(key)

                    artifact = BrokenArtifact(self.ARTIFACT)
                    events = [self.good()]
                    before = deepcopy((events, dict(artifact)))
                    self.assertEqual(self.check(events, artifact),
                                     {"passed": False,
                                      "reasons": ["invalid artifact"]})
                    self.assertEqual((events, dict(artifact)), before)
                    self.assertEqual(self.check(events, dict(artifact)),
                                     {"passed": True, "reasons": []})

    def test_artifact_comparison_failure_preserves_prior_errors(self):
        for error in (TypeError, ValueError, OSError, RuntimeError):
            with self.subTest(error=error.__name__):
                class BrokenArtifact(dict):
                    def __eq__(self, other):
                        raise error("artifact comparison failed")

                    def __ne__(self, other):
                        raise error("artifact comparison failed")

                good = self.good()
                duplicate = {"type": "note",
                             "msg": '{"source":"untrusted",' + good["msg"][1:]}
                for prefix, provenance, reasons in (
                        ([], "auto", []),
                        ([duplicate], "auto", ["note is not JSON"]),
                        ([duplicate], "reviewer",
                         ["note is not JSON", "source mismatch"])):
                    with self.subTest(provenance=provenance, duplicate=bool(prefix)):
                        artifact = BrokenArtifact(self.ARTIFACT)
                        events = prefix + [good]
                        before = deepcopy((events, dict(artifact)))
                        self.assertEqual(verify_delivery_audit(
                            events, artifact, provenance=provenance),
                            {"passed": False,
                             "reasons": reasons + ["invalid events"]})
                        self.assertEqual((events, dict(artifact)), before)
                        self.assertEqual(verify_delivery_audit(
                            events, dict(artifact), provenance=provenance),
                            {"passed": not reasons, "reasons": reasons})

    def test_provenance_source_and_artifact_failures_preserve_reason_order(self):
        class BrokenProvenance(str):
            def strip(self):
                return object()

        class BrokenSource(str):
            def strip(self):
                return object()

        class BrokenArtifact(dict):
            def __eq__(self, other):
                raise RuntimeError("artifact comparison failed")

            def __ne__(self, other):
                raise RuntimeError("artifact comparison failed")

        payload = {"source": BrokenSource("auto"),
                   "artifact": dict(self.ARTIFACT)}
        events = [self.good()]
        artifact = BrokenArtifact(self.ARTIFACT)
        provenance = BrokenProvenance("auto")
        before = deepcopy((events, dict(artifact), provenance))
        with patch("examples.verification_flow.json.loads",
                   return_value=payload):
            self.assertEqual(verify_delivery_audit(
                events, artifact, provenance=provenance),
                {"passed": False,
                 "reasons": ["invalid provenance",
                              "invalid note source",
                              "invalid events"]})
        self.assertEqual((events, dict(artifact), provenance), before)

    def test_source_and_artifact_mismatch_follow_prior_error_order(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        artifact = dict(self.ARTIFACT,
                        path=f"{self.relative_root}/alternate.html")
        malformed = {"type": "note", "msg": "{"}
        events = [malformed, self.good()]
        before = deepcopy((events, artifact))
        self.assertEqual(verify_delivery_audit(
            events, artifact, provenance="reviewer"),
            {"passed": False,
             "reasons": ["note is not JSON", "source mismatch",
                         "artifact mismatch"]})
        self.assertEqual((events, artifact), before)

    def test_multiple_parse_errors_precede_latest_source_and_artifact_mismatch(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        events = [{"type": "note", "msg": "{"}, self.good(), mismatch,
                  {"type": "note", "msg": "["}]
        before = deepcopy(events)
        self.assertEqual(self.check(iter(events)), {
            "passed": False,
            "reasons": ["note is not JSON", "note is not JSON",
                         "source mismatch", "artifact mismatch"]})
        self.assertEqual(events, before)

    def test_nonobject_payload_errors_precede_latest_mismatch(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        events = [self.note([]), self.good(), self.note(1), mismatch]
        before = deepcopy(events)
        self.assertEqual(self.check(iter(events)), {
            "passed": False,
            "reasons": ["note payload must be an object",
                         "note payload must be an object",
                         "source mismatch", "artifact mismatch"]})
        self.assertEqual(events, before)

    def test_good_note_and_unrelated_object_preserve_inputs(self):
        events = [self.note({"message": "unrelated before"}),
                  {"type": "status"},
                  {"type": "progress", "msg": "not-json {"}, self.good(),
                  self.note({"message": "unrelated after",
                             "metadata": {"owner": "other"},
                             "trace_id": "secondary-17"}),
                  {"type": "status", "msg": "still running"},
                  {"type": "progress", "msg": "[unfinished"}]
        before = deepcopy(events)
        baseline = self.check([self.good()])
        self.assertEqual(self.check(iter(events)), baseline)
        self.assertEqual(baseline, {"passed": True, "reasons": []})
        self.assertEqual(events, before)

    def test_event_iterator_failure_rejects_without_fallback(self):
        good = self.good()

        class FailingEvents:
            def __iter__(self):
                yield good
                raise RuntimeError("blackboard read interrupted")

        result = self.check(FailingEvents())
        self.assertEqual(result, {"passed": False,
                                  "reasons": ["invalid events"]})

    def test_event_iterator_failure_preserves_prior_note_errors_in_order(self):
        for malformed, reason in (({"type": "note", "msg": "{"}, "note is not JSON"),
                                  (self.note([]), "note payload must be an object")):
            with self.subTest(reason=reason):
                prefix = [self.good(), malformed]
                before = deepcopy((prefix, self.ARTIFACT))

                def interrupted():
                    yield from prefix
                    raise RuntimeError("blackboard read interrupted")

                self.assertEqual(self.check(iter(prefix)),
                                 {"passed": False, "reasons": [reason]})
                self.assertEqual(self.check(interrupted()),
                                 {"passed": False, "reasons": [reason, "invalid events"]})
                self.assertEqual((prefix, self.ARTIFACT), before)

    def test_event_iterator_failure_preserves_invalid_event_error_order(self):
        prefix = [self.good(), "not an event object"]
        before = deepcopy((prefix, self.ARTIFACT))

        def interrupted():
            yield from prefix
            raise OSError("blackboard stream closed")

        self.assertEqual(self.check(interrupted()),
                         {"passed": False,
                          "reasons": ["invalid event", "invalid events"]})
        self.assertEqual((prefix, self.ARTIFACT), before)

    def test_none_event_then_iterator_failure_keeps_both_errors(self):
        prefix = [self.good(), None]

        def interrupted():
            yield from prefix
            raise StopIteration("unexpected end")

        self.assertEqual(self.check(interrupted()),
                         {"passed": False,
                          "reasons": ["invalid event", "invalid events"]})

    def test_iterator_failure_is_not_retried(self):
        good = self.good()

        class OneShotFailure:
            def __init__(self):
                self.calls = 0

            def __iter__(self):
                self.calls += 1
                if self.calls > 1:
                    yield good
                    return
                raise RuntimeError("blackboard stream closed")

        events = OneShotFailure()
        result = self.check(events)
        self.assertEqual(result, {"passed": False,
                                  "reasons": ["invalid events", "missing delivery note"]})
        self.assertEqual(events.calls, 1)

    def test_iterator_creation_failure_returns_structured_rejection(self):
        for error in (TypeError, ValueError, OSError, RuntimeError):
            with self.subTest(error=error.__name__):
                class BrokenEvents:
                    calls = 0

                    def __iter__(self):
                        self.calls += 1
                        raise error("cannot open event stream")

                events = BrokenEvents()
                before = deepcopy(self.ARTIFACT)
                self.assertEqual(self.check(events),
                                 {"passed": False, "reasons": ["invalid events"]})
                self.assertEqual(events.calls, 1)
                self.assertEqual(verify_delivery_audit(BrokenEvents(), self.ARTIFACT,
                                                      provenance=""),
                                 {"passed": False,
                                  "reasons": ["invalid provenance", "invalid events"]})
                self.assertEqual(self.ARTIFACT, before)
        self.assertEqual(self.check(iter([self.good()])),
                         {"passed": True, "reasons": []})

    def test_event_dict_subclass_failure_is_closed_without_exception_leak(self):
        for error in (TypeError, ValueError, OSError, RuntimeError):
            with self.subTest(error=error.__name__):
                class BrokenEvent(dict):
                    def get(self, key, default=None):
                        raise error("event decode failed")

                result = self.check([BrokenEvent(type="note")])
                self.assertEqual(result, {"passed": False,
                                          "reasons": ["invalid events",
                                                        "missing delivery note"]})

    def test_note_index_failure_preserves_prior_json_error(self):
        class BrokenNote(dict):
            def __getitem__(self, key):
                raise OSError("note payload access failed")

        result = self.check([self.note({"message": "unrelated"}),
                             {"type": "note", "msg": "{"},
                             BrokenNote(type="note", msg="{}")])
        self.assertEqual(result, {"passed": False,
                                  "reasons": ["note is not JSON",
                                                "invalid events",
                                                "missing delivery note"]})

    def test_note_dict_subclass_index_failure_is_closed_without_exception_leak(self):
        for error in (TypeError, ValueError, OSError, RuntimeError):
            with self.subTest(error=error.__name__):
                class BrokenNote(dict):
                    def __getitem__(self, key):
                        raise error("note payload access failed")

                result = self.check([BrokenNote(type="note", msg="{}")])
                expected = "note is not JSON" if error in (TypeError, ValueError) else "invalid events"
                self.assertEqual(result, {"passed": False,
                                          "reasons": [expected,
                                                        "missing delivery note"]})

    def test_missing_msg_and_index_failure_share_rejection_shape(self):
        class MissingMsg(dict):
            pass

        class BrokenIndex(dict):
            def __getitem__(self, key):
                raise KeyError(key)

        events = [MissingMsg(type="note"), BrokenIndex(type="note")]
        before = deepcopy(events)
        self.assertEqual(self.check(events),
                         {"passed": False,
                          "reasons": ["note is not JSON",
                                        "note is not JSON",
                                        "missing delivery note"]})
        self.assertEqual(events, before)

    def test_missing_or_nonstring_type_is_ignored_before_index_failure(self):
        class BrokenIndex(dict):
            def __getitem__(self, key):
                raise OSError("note payload access failed")

        events = [{"msg": "{}"}, {"type": 7, "msg": "{}"},
                  BrokenIndex(type="note")]
        before = deepcopy(events)
        self.assertEqual(self.check(events),
                         {"passed": False,
                          "reasons": ["invalid events",
                                        "missing delivery note"]})
        self.assertEqual(events, before)

    def test_boolean_and_empty_type_are_ignored_around_valid_notes(self):
        events = [{"type": True, "msg": "not a note"}, self.good(),
                  {"type": "", "msg": "also not a note"}, self.good()]
        before = deepcopy(events)
        self.assertEqual(self.check(iter(events)), {"passed": True, "reasons": []})
        self.assertEqual(events, before)

    def test_case_and_whitespace_type_values_are_ignored(self):
        events = [{"type": "NOTE", "msg": "not a note"}, self.good(),
                  {"type": " note ", "msg": "still not a note"}, self.good()]
        before = deepcopy(events)
        self.assertEqual(self.check(events), {"passed": True, "reasons": []})
        self.assertEqual(events, before)

    def test_type_string_subclass_comparison_failure_is_closed(self):
        for error in (TypeError, ValueError, OSError, RuntimeError):
            with self.subTest(error=error.__name__):
                class BrokenType(str):
                    def __eq__(self, other):
                        raise error("type comparison failed")

                    def __ne__(self, other):
                        raise error("type comparison failed")

                events = [self.note({"message": "unrelated"}),
                          {"type": BrokenType("note"), "msg": "{}"}]
                before_type = events[1]["type"]
                before_msg = events[1]["msg"]
                self.assertEqual(self.check(events),
                                 {"passed": False,
                                  "reasons": ["invalid events",
                                                "missing delivery note"]})
                self.assertIs(events[1]["type"], before_type)
                self.assertEqual(events[1]["msg"], before_msg)

    def test_type_comparison_failure_preserves_prior_payload_error_order(self):
        class BrokenType(str):
            def __eq__(self, other):
                raise RuntimeError("type comparison failed")

            def __ne__(self, other):
                raise RuntimeError("type comparison failed")

        events = [self.note([]), {"type": BrokenType("note"), "msg": "{}"}]
        before_first = deepcopy(events[0])
        before_type = events[1]["type"]
        before_msg = events[1]["msg"]
        self.assertEqual(self.check(iter(events)), {
            "passed": False,
            "reasons": ["note payload must be an object",
                         "invalid events", "missing delivery note"]})
        self.assertEqual(events[0], before_first)
        self.assertIs(events[1]["type"], before_type)
        self.assertEqual(events[1]["msg"], before_msg)

    def test_type_comparison_failure_after_valid_note_rejects_without_losing_note(self):
        class BrokenType(str):
            def __eq__(self, other):
                raise RuntimeError("type comparison failed")

            def __ne__(self, other):
                raise RuntimeError("type comparison failed")

        events = [self.good(), {"type": BrokenType("note"), "msg": "{}"}]
        before_first = deepcopy(events[0])
        before_type = events[1]["type"]
        before_msg = events[1]["msg"]
        self.assertEqual(self.check(iter(events)), {
            "passed": False, "reasons": ["invalid events"]})
        self.assertEqual(events[0], before_first)
        self.assertIs(events[1]["type"], before_type)
        self.assertEqual(events[1]["msg"], before_msg)

    def test_type_failure_after_payload_error_and_iterator_interrupt_keeps_order(self):
        class BrokenType(str):
            def __eq__(self, other):
                raise RuntimeError("type comparison failed")

            def __ne__(self, other):
                raise RuntimeError("type comparison failed")

        prefix = [self.note([]),
                  {"type": BrokenType("note"), "msg": "{}"}]
        before_first = deepcopy(prefix[0])
        before_type = prefix[1]["type"]
        before_msg = prefix[1]["msg"]

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        self.assertEqual(self.check(interrupted()), {
            "passed": False,
            "reasons": ["note payload must be an object",
                         "invalid events", "missing delivery note"]})
        self.assertEqual(prefix[0], before_first)
        self.assertIs(prefix[1]["type"], before_type)
        self.assertEqual(prefix[1]["msg"], before_msg)

    def test_type_failure_across_notes_preserves_parse_error_and_valid_note(self):
        class BrokenType(str):
            def __eq__(self, other):
                raise RuntimeError("type comparison failed")

            def __ne__(self, other):
                raise RuntimeError("type comparison failed")

        events = [{"type": "note", "msg": "{"}, self.good(),
                  {"type": BrokenType("note"), "msg": "{}"}]
        before_first = deepcopy(events[0])
        before_second = deepcopy(events[1])
        before_type = events[2]["type"]
        before_msg = events[2]["msg"]
        self.assertEqual(self.check(iter(events)), {
            "passed": False,
            "reasons": ["note is not JSON", "invalid events"]})
        self.assertEqual(events[0], before_first)
        self.assertEqual(events[1], before_second)
        self.assertIs(events[2]["type"], before_type)
        self.assertEqual(events[2]["msg"], before_msg)

    def test_type_failure_orders_with_source_and_artifact_mismatches(self):
        class BrokenType(str):
            def __eq__(self, other):
                raise RuntimeError("type comparison failed")

            def __ne__(self, other):
                raise RuntimeError("type comparison failed")

        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatched = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        events = [{"type": "note", "msg": "{"}, mismatched,
                  {"type": BrokenType("note"), "msg": "{}"}]
        before_first = deepcopy(events[0])
        before_second = deepcopy(events[1])
        before_type = events[2]["type"]
        before_msg = events[2]["msg"]
        self.assertEqual(self.check(iter(events)), {
            "passed": False,
            "reasons": ["note is not JSON", "invalid events",
                         "source mismatch", "artifact mismatch"]})
        self.assertEqual(events[0], before_first)
        self.assertEqual(events[1], before_second)
        self.assertIs(events[2]["type"], before_type)
        self.assertEqual(events[2]["msg"], before_msg)

    def test_unknown_event_and_missing_note_field_precede_type_failure(self):
        class BrokenType(str):
            def __eq__(self, other):
                raise RuntimeError("type comparison failed")

            def __ne__(self, other):
                raise RuntimeError("type comparison failed")

        events = [{"type": "status"}, {"type": "note"},
                  {"type": BrokenType("note"), "msg": "{}"}]
        before_prefix = deepcopy(events[:2])
        before_type = events[2]["type"]
        before_msg = events[2]["msg"]
        self.assertEqual(self.check(iter(events)), {
            "passed": False,
            "reasons": ["note is not JSON",
                         "invalid events", "missing delivery note"]})
        self.assertEqual(events[:2], before_prefix)
        self.assertIs(events[2]["type"], before_type)
        self.assertEqual(events[2]["msg"], before_msg)

    def test_note_index_error_before_type_failure_keeps_rejection_order(self):
        class BrokenType(str):
            def __eq__(self, other):
                raise RuntimeError("type comparison failed")

            def __ne__(self, other):
                raise RuntimeError("type comparison failed")

        first = {"type": "note"}
        second = {"type": BrokenType("note"), "msg": "{}"}
        events = [first, second]
        before_first = deepcopy(first)
        before_type = second["type"]
        before_msg = second["msg"]
        self.assertEqual(self.check(iter(events)), {
            "passed": False,
            "reasons": ["note is not JSON",
                         "invalid events", "missing delivery note"]})
        self.assertEqual(first, before_first)
        self.assertIs(second["type"], before_type)
        self.assertEqual(second["msg"], before_msg)

    def test_note_field_access_error_after_valid_note_rejects_without_fallback(self):
        class BrokenNote(dict):
            def __getitem__(self, key):
                raise RuntimeError("note field unavailable")

        events = [self.good(), BrokenNote(type="note", msg="{}")]
        before_first = deepcopy(events[0])
        before_second = dict(events[1])
        self.assertEqual(self.check(iter(events)), {
            "passed": False, "reasons": ["invalid events"]})
        self.assertEqual(events[0], before_first)
        self.assertEqual(dict(events[1]), before_second)

    def test_note_field_error_precedes_latest_source_and_artifact_mismatch(self):
        class BrokenNote(dict):
            def __getitem__(self, key):
                raise RuntimeError("note field unavailable")

        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        events = [mismatch, BrokenNote(type="note", msg="{}")]
        before_first = deepcopy(events[0])
        before_second = dict(events[1])
        self.assertEqual(self.check(iter(events)), {
            "passed": False,
            "reasons": ["invalid events", "source mismatch",
                         "artifact mismatch"]})
        self.assertEqual(events[0], before_first)
        self.assertEqual(dict(events[1]), before_second)

    def test_note_field_error_keeps_parse_error_across_unknown_event(self):
        class BrokenNote(dict):
            def __getitem__(self, key):
                raise RuntimeError("note field unavailable")

        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        events = [{"type": "note", "msg": "{"},
                  {"type": "status", "msg": "ignored"},
                  mismatch, BrokenNote(type="note", msg="{}")]
        before = deepcopy(events[:3])
        before_broken = dict(events[3])
        self.assertEqual(self.check(iter(events)), {
            "passed": False,
            "reasons": ["note is not JSON", "invalid events",
                         "source mismatch", "artifact mismatch"]})
        self.assertEqual(events[:3], before)
        self.assertEqual(dict(events[3]), before_broken)

    def test_note_field_error_keeps_provenance_and_source_validation_order(self):
        class BrokenProvenance(str):
            def strip(self):
                return object()

        class BrokenSource(str):
            def strip(self):
                return object()

        class BrokenNote(dict):
            def __getitem__(self, key):
                raise RuntimeError("note field unavailable")

        payload = {"source": BrokenSource("reviewer"),
                   "artifact": dict(self.ARTIFACT)}
        events = [self.good(), BrokenNote(type="note", msg="{}")]
        before_events = deepcopy(events)
        provenance = BrokenProvenance("auto")
        with patch("examples.verification_flow.json.loads",
                   return_value=payload):
            self.assertEqual(verify_delivery_audit(
                events, self.ARTIFACT, provenance=provenance), {
                "passed": False,
                "reasons": ["invalid provenance",
                             "invalid note source", "invalid events",
                             "source mismatch"]})
        self.assertEqual(events, before_events)

    def test_artifact_field_error_follows_provenance_and_source_failures(self):
        class BrokenProvenance(str):
            def strip(self):
                return object()

        class BrokenSource(str):
            def strip(self):
                return object()

            def __ne__(self, other):
                raise RuntimeError("source comparison failed")

        class BrokenArtifact(dict):
            def get(self, key, default=None):
                if key == "path":
                    raise OSError("artifact path unavailable")
                return super().get(key, default)

        payload = {"source": BrokenSource("auto"),
                   "artifact": dict(self.ARTIFACT)}
        events = [self.good()]
        artifact = BrokenArtifact(self.ARTIFACT)
        provenance = BrokenProvenance("auto")
        before = deepcopy((events, dict(artifact), provenance))
        with patch("examples.verification_flow.json.loads",
                   return_value=payload):
            self.assertEqual(verify_delivery_audit(
                events, artifact, provenance=provenance), {
                "passed": False,
                "reasons": ["invalid provenance", "invalid artifact",
                             "invalid note source", "invalid events"]})
        self.assertEqual((events, dict(artifact), provenance), before)

    def test_source_comparison_error_follows_artifact_field_error(self):
        class BrokenSource(str):
            def __ne__(self, other):
                raise RuntimeError("source comparison failed")

        class BrokenArtifact(dict):
            def get(self, key, default=None):
                if key == "path":
                    raise OSError("artifact path unavailable")
                return super().get(key, default)

        payload = {"source": BrokenSource("auto"),
                   "artifact": dict(self.ARTIFACT)}
        events = [self.good()]
        artifact = BrokenArtifact(self.ARTIFACT)
        before = deepcopy((events, dict(artifact)))
        with patch("examples.verification_flow.json.loads",
                   return_value=payload):
            self.assertEqual(verify_delivery_audit(
                events, artifact, provenance="auto"), {
                "passed": False,
                "reasons": ["invalid artifact", "invalid events"]})
        self.assertEqual((events, dict(artifact)), before)

    def test_source_comparison_error_follows_invalid_artifact_and_parse_error(self):
        class BrokenSource(str):
            def __ne__(self, other):
                raise RuntimeError("source comparison failed")

        artifact = dict(self.ARTIFACT, path="")
        events = [{"type": "note", "msg": "{"}, self.good()]
        before = deepcopy((events, artifact))
        payload = {"source": BrokenSource("auto"),
                   "artifact": dict(self.ARTIFACT)}

        def decode(raw, *args, **kwargs):
            if raw == "{":
                raise ValueError("malformed note")
            return payload

        with patch("examples.verification_flow.json.loads", side_effect=decode):
            self.assertEqual(verify_delivery_audit(
                events, artifact, provenance="auto"), {
                "passed": False,
                "reasons": ["invalid artifact", "note is not JSON",
                             "invalid events"]})
        self.assertEqual((events, artifact), before)

    def test_comparison_errors_follow_iterator_interrupt(self):
        class BrokenSource(str):
            def __ne__(self, other):
                raise RuntimeError("source comparison failed")

        class BrokenArtifact(dict):
            def __eq__(self, other):
                raise RuntimeError("artifact comparison failed")

            def __ne__(self, other):
                raise RuntimeError("artifact comparison failed")

        def interrupted(good):
            yield good
            raise OSError("event stream interrupted")

        good = self.good()
        before = deepcopy((good, self.ARTIFACT))
        self.assertEqual(verify_delivery_audit(
            interrupted(good), self.ARTIFACT,
            provenance=BrokenSource("auto")), {
            "passed": False,
            "reasons": ["invalid events", "invalid events"]})
        artifact = BrokenArtifact(self.ARTIFACT)
        self.assertEqual(verify_delivery_audit(
            interrupted(good), artifact, provenance="reviewer"), {
            "passed": False,
            "reasons": ["invalid events", "source mismatch",
                         "invalid events"]})
        self.assertEqual((good, self.ARTIFACT), before)

    def test_iterator_interrupt_after_parse_error_preserves_latest_mismatch(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        prefix = [{"type": "note", "msg": "{"}, mismatch]
        before = deepcopy(prefix)

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        self.assertEqual(self.check(interrupted()), {
            "passed": False,
            "reasons": ["note is not JSON", "invalid events",
                         "source mismatch", "artifact mismatch"]})
        self.assertEqual(prefix, before)

    def test_iterator_mutation_is_visible_to_next_audit_call(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        event = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        events = [event]

        def mutating_iterator():
            yield event
            event["msg"] = self.good()["msg"]

        self.assertEqual(self.check(mutating_iterator()), {
            "passed": False,
            "reasons": ["source mismatch", "artifact mismatch"]})
        self.assertEqual(self.check(events), {"passed": True, "reasons": []})

    def test_iterator_list_append_and_removal_affect_later_events(self):
        mismatch = self.note({
            "source": "reviewer",
            "artifact": dict(self.ARTIFACT)})
        events = [self.good()]
        underlying = iter(events)

        def append_during_iteration():
            yield next(underlying)
            events.append(mismatch)
            yield from underlying

        expected = {"passed": False, "reasons": ["source mismatch"]}
        self.assertEqual(self.check(append_during_iteration()), expected)
        self.assertEqual(self.check(events), expected)

        malformed = {"type": "note", "msg": "{"}
        events = [malformed, self.good()]

        def remove_during_iteration():
            yield events[0]
            events.pop(0)
            yield from events

        self.assertEqual(self.check(remove_during_iteration()), {
            "passed": False, "reasons": ["note is not JSON"]})
        self.assertEqual(self.check(events), {"passed": True, "reasons": []})

    def test_iterator_list_append_then_interrupt_preserves_reason_order(self):
        malformed = {"type": "note", "msg": "{"}
        mismatch = self.note({"source": "reviewer",
                              "artifact": dict(self.ARTIFACT)})
        events = [malformed]

        def mutate_then_interrupt():
            yield events[0]
            events.append(mismatch)
            yield events[-1]
            raise OSError("event stream interrupted")

        self.assertEqual(self.check(mutate_then_interrupt()), {
            "passed": False,
            "reasons": ["note is not JSON", "invalid events",
                         "source mismatch"]})
        self.assertEqual(self.check(events), {
            "passed": False,
            "reasons": ["note is not JSON", "source mismatch"]})

    def test_repeated_interruptions_after_one_list_append_are_stable(self):
        malformed = {"type": "note", "msg": "{"}
        mismatch = self.note({"source": "reviewer",
                              "artifact": dict(self.ARTIFACT)})
        events = [malformed]
        expected = {"passed": False,
                    "reasons": ["note is not JSON", "invalid events",
                                 "source mismatch"]}

        def mutate_once_then_interrupt():
            yield events[0]
            if len(events) == 1:
                events.append(mismatch)
            yield events[-1]
            raise OSError("event stream interrupted")

        for _ in range(2):
            self.assertEqual(self.check(mutate_once_then_interrupt()), expected)
        self.assertEqual(self.check(events), {
            "passed": False,
            "reasons": ["note is not JSON", "source mismatch"]})

    def test_iterator_removal_then_interrupt_keeps_current_and_later_errors(self):
        malformed = {"type": "note", "msg": "{"}
        events = [malformed, self.good()]

        def remove_unprocessed_then_interrupt():
            yield events[0]
            events.pop(1)
            raise OSError("event stream interrupted")

        self.assertEqual(self.check(remove_unprocessed_then_interrupt()), {
            "passed": False,
            "reasons": ["note is not JSON", "invalid events",
                         "missing delivery note"]})
        self.assertEqual(self.check(events), {
            "passed": False,
            "reasons": ["note is not JSON", "missing delivery note"]})

    def test_iterator_list_change_then_normal_iteration_converges(self):
        malformed = {"type": "note", "msg": "{"}
        events = [malformed, self.good()]

        def remove_current_then_continue():
            yield events[0]
            events.pop(0)
            yield from events

        self.assertEqual(self.check(remove_current_then_continue()), {
            "passed": False, "reasons": ["note is not JSON"]})
        self.assertEqual(self.check(events), {"passed": True, "reasons": []})
        self.assertEqual(self.check(events), {"passed": True, "reasons": []})

    def test_iterator_replacement_of_unprocessed_event_converges(self):
        mismatch = self.note({"source": "reviewer",
                              "artifact": dict(self.ARTIFACT)})
        events = [self.good(), mismatch]

        def replace_then_continue():
            yield events[0]
            events[1] = self.good()
            yield events[1]

        self.assertEqual(self.check(replace_then_continue()), {
            "passed": True, "reasons": []})
        self.assertEqual(self.check(events), {"passed": True, "reasons": []})

    def test_iterator_replacement_keeps_later_events_in_order(self):
        mismatch = self.note({"source": "reviewer",
                              "artifact": dict(self.ARTIFACT)})
        malformed = {"type": "note", "msg": "{"}
        events = [self.good(), mismatch, malformed]
        underlying = iter(events)

        def replace_then_continue():
            yield next(underlying)
            events[1] = self.good()
            yield from underlying

        self.assertEqual(self.check(replace_then_continue()), {
            "passed": False, "reasons": ["note is not JSON"]})
        self.assertEqual(self.check(events), {
            "passed": False, "reasons": ["note is not JSON"]})

    def test_iterator_replacing_multiple_pending_events_keeps_reason_order(self):
        mismatch = self.note({"source": "reviewer",
                              "artifact": dict(self.ARTIFACT)})
        malformed = {"type": "note", "msg": "{"}
        events = [self.good(), mismatch, malformed]
        underlying = iter(events)

        def replace_two_then_continue():
            yield next(underlying)
            events[1] = self.good()
            events[2] = mismatch
            yield from underlying

        expected = {"passed": False, "reasons": ["source mismatch"]}
        self.assertEqual(self.check(replace_two_then_continue()), expected)
        self.assertEqual(self.check(events), expected)

    def test_iterator_replacement_then_append_is_seen_in_order(self):
        mismatch = self.note({"source": "reviewer",
                              "artifact": dict(self.ARTIFACT)})
        events = [self.good(), self.note({"source": "reviewer",
                                         "artifact": dict(self.ARTIFACT)}),
                  self.good()]
        underlying = iter(events)

        def replace_append_then_continue():
            yield next(underlying)
            events[1] = self.good()
            events.append(mismatch)
            yield from underlying

        expected = {"passed": False, "reasons": ["source mismatch"]}
        self.assertEqual(self.check(replace_append_then_continue()), expected)
        self.assertEqual(self.check(events), expected)

    def test_iterator_replacement_append_then_remove_tail(self):
        mismatch = self.note({"source": "reviewer",
                              "artifact": dict(self.ARTIFACT)})
        malformed = {"type": "note", "msg": "{"}
        events = [self.good(), mismatch, malformed]
        underlying = iter(events)

        def mutate_then_continue():
            yield next(underlying)
            events[1] = self.good()
            events.append(mismatch)
            events.pop()
            yield from underlying

        expected = {"passed": False, "reasons": ["note is not JSON"]}
        self.assertEqual(self.check(mutate_then_continue()), expected)
        self.assertEqual(self.check(events), expected)

    def test_iterator_replacement_remove_then_interrupt_keeps_processed_note(self):
        mismatch = self.note({"source": "reviewer",
                              "artifact": dict(self.ARTIFACT)})
        events = [self.good(), self.good()]
        underlying = iter(events)

        def mutate_remove_then_interrupt():
            yield next(underlying)
            events[1] = mismatch
            yield events[1]
            events.pop()
            raise OSError("event stream interrupted")

        self.assertEqual(self.check(mutate_remove_then_interrupt()), {
            "passed": False,
            "reasons": ["invalid events", "source mismatch"]})
        self.assertEqual(self.check(events), {"passed": True, "reasons": []})

    def test_same_mutating_iterator_reaudit_does_not_reuse_prior_notes_or_errors(self):
        events = [self.good(), self.good()]
        mismatch = self.note({"source": "reviewer", "artifact": dict(self.ARTIFACT)})
        malformed = {"type": "note", "msg": "{"}
        underlying = iter(events)

        class InterruptedIterator:
            reads = 0

            def __iter__(self):
                return self

            def __next__(self):
                self.reads += 1
                if self.reads == 2:
                    events[1] = mismatch
                    events.append(malformed)
                    raise OSError("interrupted after history mutation")
                return next(underlying)

        stream = InterruptedIterator()
        self.assertEqual(self.check(stream), {
            "passed": False, "reasons": ["invalid events"]})
        mutated = deepcopy(events)
        expected = {"passed": False, "reasons": ["note is not JSON", "source mismatch"]}
        self.assertEqual(self.check(stream), expected)
        self.assertEqual(self.check(events), expected)
        self.assertEqual(events, mutated)
        self.assertEqual(self.check(stream), {
            "passed": False, "reasons": ["missing delivery note"]})
        events[:] = [self.good()]
        self.assertEqual(self.check(stream), {
            "passed": False, "reasons": ["missing delivery note"]})
        self.assertEqual(self.check(events), {"passed": True, "reasons": []})

    def test_retry_full_snapshot_keeps_errors_from_consumed_prefix(self):
        events = [self.good(), {"type": "note", "msg": "{"}, self.good()]
        before = deepcopy((events, self.ARTIFACT))
        underlying = iter(events)

        class InterruptedOnce:
            reads = 0

            def __iter__(self):
                return self

            def __next__(self):
                self.reads += 1
                if self.reads == 3:
                    raise OSError("snapshot read interrupted")
                return next(underlying)

        stream = InterruptedOnce()
        self.assertEqual(self.check(stream), {
            "passed": False, "reasons": ["note is not JSON", "invalid events"]})
        # Resuming a cursor checks only its suffix, never the complete history.
        self.assertEqual(self.check(stream), {"passed": True, "reasons": []})
        self.assertEqual(self.check(iter(events)), {
            "passed": False, "reasons": ["note is not JSON"]})
        self.assertEqual((events, self.ARTIFACT), before)

    def test_iterator_replacement_then_interrupt_preserves_updated_result(self):
        malformed = {"type": "note", "msg": "{"}
        mismatch = self.note({"source": "reviewer",
                              "artifact": dict(self.ARTIFACT)})
        events = [self.good(), malformed]

        def replace_then_interrupt():
            yield events[0]
            events[1] = mismatch
            yield events[1]
            raise OSError("event stream interrupted")

        self.assertEqual(self.check(replace_then_interrupt()), {
            "passed": False,
            "reasons": ["invalid events", "source mismatch"]})
        self.assertEqual(self.check(events), {
            "passed": False, "reasons": ["source mismatch"]})

    def test_repeated_replacement_interruptions_keep_reason_order(self):
        malformed = {"type": "note", "msg": "{"}
        mismatch = self.note({"source": "reviewer",
                              "artifact": dict(self.ARTIFACT)})
        events = [self.good(), malformed]

        def replace_then_interrupt():
            yield events[0]
            events[1] = mismatch
            yield events[1]
            raise OSError("event stream interrupted")

        expected = {"passed": False,
                    "reasons": ["invalid events", "source mismatch"]}
        self.assertEqual(self.check(replace_then_interrupt()), expected)
        self.assertEqual(self.check(replace_then_interrupt()), expected)
        self.assertEqual(self.check(events), {
            "passed": False, "reasons": ["source mismatch"]})

    def test_parse_and_iterator_errors_precede_repeated_comparison_errors(self):
        class BrokenSource(str):
            def __ne__(self, other):
                raise RuntimeError("source comparison failed")

        class BrokenArtifact(dict):
            def __eq__(self, other):
                raise RuntimeError("artifact comparison failed")

            def __ne__(self, other):
                raise RuntimeError("artifact comparison failed")

        good = self.good()
        prefix = [{"type": "note", "msg": "{"}, good]
        before = deepcopy((prefix, self.ARTIFACT))

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        self.assertEqual(verify_delivery_audit(
            interrupted(), self.ARTIFACT, provenance=BrokenSource("auto")), {
            "passed": False,
            "reasons": ["note is not JSON", "invalid events",
                         "invalid events"]})
        artifact = BrokenArtifact(self.ARTIFACT)
        self.assertEqual(verify_delivery_audit(
            interrupted(), artifact, provenance="reviewer"), {
            "passed": False,
            "reasons": ["note is not JSON", "invalid events",
                         "source mismatch", "invalid events"]})
        self.assertEqual((prefix, self.ARTIFACT), before)

    def test_repeated_comparison_error_stays_closed_around_unknown_and_valid_notes(self):
        class BrokenSource(str):
            def __ne__(self, other):
                raise RuntimeError("source comparison failed")

        payload = {"source": BrokenSource("auto"),
                   "artifact": dict(self.ARTIFACT)}
        events = [self.good(), {"type": "status"}, self.good()]
        before = deepcopy(events)
        with patch("examples.verification_flow.json.loads",
                   return_value=payload):
            expected = {"passed": False, "reasons": ["invalid events"]}
            self.assertEqual(self.check(iter(events)), expected)
            self.assertEqual(self.check(iter(events)), expected)
        self.assertEqual(events, before)

        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        recovered = [mismatch, self.good(), {"type": "status"}]
        self.assertEqual(self.check(iter(recovered)), {
            "passed": True, "reasons": []})

    def test_repeated_comparison_error_with_invalid_artifact_and_provenance(self):
        class BrokenProvenance(str):
            def strip(self):
                return object()

            def __ne__(self, other):
                raise RuntimeError("source comparison failed")

        artifact = dict(self.ARTIFACT, path="")
        events = [self.good()]
        before = deepcopy((events, artifact))
        provenance = BrokenProvenance("auto")
        expected = {"passed": False,
                    "reasons": ["invalid provenance",
                                 "invalid artifact",
                                 "invalid events"]}
        self.assertEqual(verify_delivery_audit(
            events, artifact, provenance=provenance), expected)
        self.assertEqual(verify_delivery_audit(
            events, artifact, provenance=provenance), expected)
        self.assertEqual((events, artifact), before)

    def test_repeated_comparison_error_keeps_duplicate_reason_order(self):
        class BrokenProvenance(str):
            def strip(self):
                return object()

            def __ne__(self, other):
                raise RuntimeError("source comparison failed")

        events = [{"type": "note", "msg": "{"},
                  {"type": "note", "msg": "{"},
                  self.good()]
        artifact = dict(self.ARTIFACT, path="")
        provenance = BrokenProvenance("auto")
        payload = {"source": BrokenProvenance("auto"),
                   "artifact": {"path": ""}}
        expected = {"passed": False,
                    "reasons": ["invalid provenance",
                                 "invalid artifact",
                                 "note is not JSON",
                                 "note is not JSON",
                                 "invalid note source",
                                 "invalid note artifact",
                                 "invalid events"]}
        before = deepcopy((events, artifact))
        for _ in range(2):
            with patch("examples.verification_flow.json.loads",
                       side_effect=[ValueError("bad"), ValueError("bad"),
                                    payload]):
                self.assertEqual(verify_delivery_audit(
                    events, artifact, provenance=provenance), expected)
        self.assertEqual((events, artifact), before)

    def test_repeated_comparison_error_with_iterator_interruptions_keeps_order(self):
        class BrokenProvenance(str):
            def strip(self):
                return object()

            def __ne__(self, other):
                raise RuntimeError("source comparison failed")

        prefix = [{"type": "note", "msg": "{"}, self.good()]
        artifact = dict(self.ARTIFACT, path="")
        provenance = BrokenProvenance("auto")
        expected = {"passed": False,
                    "reasons": ["invalid provenance",
                                 "invalid artifact",
                                 "note is not JSON",
                                 "invalid events",
                                 "invalid events"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy((prefix, artifact))
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                interrupted(), artifact, provenance=provenance), expected)
        self.assertEqual((prefix, artifact), before)

    def test_repeated_interruptions_converge_with_missing_note_and_comparison_error(self):
        class BrokenProvenance(str):
            def strip(self):
                return object()

            def __ne__(self, other):
                raise RuntimeError("source comparison failed")

        artifact = dict(self.ARTIFACT, path="")
        provenance = BrokenProvenance("auto")

        def empty_interrupt():
            raise OSError("event stream interrupted")
            yield  # pragma: no cover

        missing = {"passed": False,
                   "reasons": ["invalid provenance",
                                "invalid artifact",
                                "invalid events",
                                "missing delivery note"]}
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                empty_interrupt(), artifact, provenance=provenance), missing)

        payload = {"source": BrokenProvenance("auto"),
                   "artifact": dict(self.ARTIFACT)}

        def comparison_interrupt():
            yield self.good()
            raise OSError("event stream interrupted")

        compared = {"passed": False,
                    "reasons": ["invalid provenance",
                                 "invalid artifact",
                                 "invalid note source",
                                 "invalid events",
                                 "invalid events"]}
        for _ in range(2):
            with patch("examples.verification_flow.json.loads",
                       return_value=payload):
                self.assertEqual(verify_delivery_audit(
                    comparison_interrupt(), artifact, provenance=provenance),
                    compared)

    def test_repeated_interruptions_with_unknown_and_payload_errors_keep_order(self):
        class BrokenSource(str):
            def strip(self):
                return object()

            def __ne__(self, other):
                raise RuntimeError("source comparison failed")

        prefix = [{"type": "status"},
                  {"type": "note", "msg": "{"},
                  self.good()]
        provenance = BrokenSource("auto")
        payload = {"source": BrokenSource("auto"),
                   "artifact": dict(self.ARTIFACT)}
        expected = {"passed": False,
                    "reasons": ["invalid provenance",
                                 "note is not JSON",
                                 "invalid note source",
                                 "invalid events",
                                 "invalid events"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            with patch("examples.verification_flow.json.loads",
                       side_effect=[ValueError("bad"), payload]):
                self.assertEqual(verify_delivery_audit(
                    interrupted(), self.ARTIFACT, provenance=provenance),
                    expected)
        self.assertEqual(prefix, before)

    def test_repeated_interruptions_with_multiple_payload_errors_keep_mismatch_order(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        prefix = [{"type": "note", "msg": "{"},
                  self.note([]), mismatch]
        expected = {"passed": False,
                    "reasons": ["note is not JSON",
                                 "note payload must be an object",
                                 "invalid events",
                                 "source mismatch",
                                 "artifact mismatch"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                interrupted(), self.ARTIFACT, provenance="auto"), expected)
        self.assertEqual(prefix, before)

    def test_multiple_payload_errors_then_valid_recovery_still_reject_interrupt(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        prefix = [{"type": "note", "msg": "{"},
                  self.note([]), mismatch, self.good()]
        expected = {"passed": False,
                    "reasons": ["note is not JSON",
                                 "note payload must be an object",
                                 "invalid events"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                interrupted(), self.ARTIFACT, provenance="auto"), expected)
        self.assertEqual(prefix, before)

    def test_valid_recovery_then_late_payload_error_and_unknown_keep_order(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        prefix = [{"type": "note", "msg": "{"}, mismatch,
                  self.good(), {"type": "status"},
                  {"type": "note", "msg": "{"}]
        expected = {"passed": False,
                    "reasons": ["note is not JSON",
                                 "note is not JSON",
                                 "invalid events"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                interrupted(), self.ARTIFACT, provenance="auto"), expected)
        self.assertEqual(prefix, before)

    def test_late_nonobject_and_invalid_fields_after_recovery_keep_order(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        late_invalid = self.note({"source": "  ",
                                  "artifact": {"path": ""}})
        prefix = [mismatch, self.good(), self.note([]),
                  {"type": "status"}, late_invalid]
        expected = {"passed": False,
                    "reasons": ["note payload must be an object",
                                 "invalid note source",
                                 "invalid note artifact",
                                 "invalid events",
                                 "source mismatch",
                                 "artifact mismatch"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                interrupted(), self.ARTIFACT, provenance="auto"), expected)
        self.assertEqual(prefix, before)

    def test_late_invalid_fields_then_valid_recovery_still_reject_interrupt(self):
        late_invalid = self.note({"source": "  ",
                                  "artifact": {"path": ""}})
        prefix = [late_invalid, self.good(), {"type": "status"}]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "invalid events"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                interrupted(), self.ARTIFACT, provenance="auto"), expected)
        self.assertEqual(prefix, before)

    def test_multiple_late_invalid_fields_recovery_and_mismatch_accumulate(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        first_invalid = self.note({"source": "  ",
                                   "artifact": {"path": ""}})
        second_invalid = self.note({"source": 7, "artifact": None})
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        prefix = [first_invalid, self.good(), second_invalid,
                  self.good(), mismatch]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "invalid note source",
                                 "invalid note artifact",
                                 "invalid events",
                                 "source mismatch",
                                 "artifact mismatch"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                interrupted(), self.ARTIFACT, provenance="auto"), expected)
        self.assertEqual(prefix, before)

    def test_repeated_field_errors_then_recovery_interrupt_without_mismatch(self):
        first_invalid = self.note({"source": "  ",
                                   "artifact": {"path": ""}})
        second_invalid = self.note({"source": 7, "artifact": None})
        prefix = [first_invalid, second_invalid, self.good(),
                  {"type": "status"}]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "invalid note source",
                                 "invalid note artifact",
                                 "invalid events"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                interrupted(), self.ARTIFACT, provenance="auto"), expected)
        self.assertEqual(prefix, before)

    def test_repeated_field_errors_then_mismatch_without_recovery_keep_order(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        first_invalid = self.note({"source": "  ",
                                   "artifact": {"path": ""}})
        second_invalid = self.note({"source": 7, "artifact": None})
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        prefix = [first_invalid, second_invalid, mismatch]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "invalid note source",
                                 "invalid note artifact",
                                 "invalid events",
                                 "source mismatch",
                                 "artifact mismatch"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                interrupted(), self.ARTIFACT, provenance="auto"), expected)
        self.assertEqual(prefix, before)

    def test_field_errors_mismatch_then_recovery_reject_interrupt_without_mismatch(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        first_invalid = self.note({"source": "  ",
                                   "artifact": {"path": ""}})
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        second_invalid = self.note({"source": 7, "artifact": None})
        prefix = [first_invalid, mismatch, second_invalid,
                  self.good(), {"type": "status"}]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "invalid note source",
                                 "invalid note artifact",
                                 "invalid events"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                interrupted(), self.ARTIFACT, provenance="auto"), expected)
        self.assertEqual(prefix, before)

    def test_recovery_then_mismatch_and_fields_keep_latest_mismatch_on_interrupt(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        late_invalid = self.note({"source": "  ",
                                  "artifact": {"path": ""}})
        prefix = [self.good(), mismatch, late_invalid, self.good(), mismatch]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "invalid events",
                                 "source mismatch",
                                 "artifact mismatch"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                interrupted(), self.ARTIFACT, provenance="auto"), expected)
        self.assertEqual(prefix, before)

    def test_consecutive_mismatch_recovery_and_late_field_keep_latest_order(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        second_mismatch = self.note({
            "source": "other",
            "artifact": dict(self.ARTIFACT)})
        late_invalid = self.note({"source": "  ",
                                  "artifact": {"path": ""}})
        prefix = [mismatch, second_mismatch, self.good(),
                  late_invalid, mismatch]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "invalid events",
                                 "source mismatch",
                                 "artifact mismatch"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                interrupted(), self.ARTIFACT, provenance="auto"), expected)
        self.assertEqual(prefix, before)

    def test_repeated_mismatch_and_recovery_then_payload_error_rejects_interrupt(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        prefix = [mismatch, self.good(), mismatch, self.good(),
                  self.note([])]
        expected = {"passed": False,
                    "reasons": ["note payload must be an object",
                                 "invalid events"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                interrupted(), self.ARTIFACT, provenance="auto"), expected)
        self.assertEqual(prefix, before)

    def test_recovery_then_late_invalid_fields_and_mismatch_keep_order(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        late_invalid = self.note({"source": "  ",
                                  "artifact": {"path": ""}})
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        prefix = [self.good(), late_invalid, mismatch]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "invalid events",
                                 "source mismatch",
                                 "artifact mismatch"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                interrupted(), self.ARTIFACT, provenance="auto"), expected)
        self.assertEqual(prefix, before)

    def test_late_fields_multiple_recoveries_and_mismatch_with_unknown_keep_order(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        late_invalid = self.note({"source": "  ",
                                  "artifact": {"path": ""}})
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        prefix = [self.good(), late_invalid, self.good(), mismatch,
                  {"type": "status"}, self.good(), mismatch]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "invalid events",
                                 "source mismatch",
                                 "artifact mismatch"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                interrupted(), self.ARTIFACT, provenance="auto"), expected)
        self.assertEqual(prefix, before)

    def test_multiple_recoveries_without_mismatch_keep_late_field_errors_on_interrupt(self):
        first_invalid = self.note({"source": "  ",
                                   "artifact": {"path": ""}})
        second_invalid = self.note({"source": 7, "artifact": None})
        prefix = [self.good(), first_invalid, self.good(),
                  second_invalid, {"type": "status"}, self.good()]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "invalid note source",
                                 "invalid note artifact",
                                 "invalid events"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                interrupted(), self.ARTIFACT, provenance="auto"), expected)
        self.assertEqual(prefix, before)

    def test_recovery_mismatch_unknown_and_invalid_note_without_interrupt_keep_order(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        events = [mismatch, self.good(), {"type": "status"}, invalid]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "source mismatch",
                                 "artifact mismatch"]}
        before = deepcopy(events)
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                events, self.ARTIFACT, provenance="auto"), expected)
        self.assertEqual(events, before)

    def test_multiple_invalid_notes_without_delivery_note_keep_missing_reason_order(self):
        events = [{"type": "status"}, self.note([]),
                  {"type": "note", "msg": "{"},
                  {"type": "status"}]
        expected = {"passed": False,
                    "reasons": ["note payload must be an object",
                                 "note is not JSON",
                                 "missing delivery note"]}
        before = deepcopy(events)
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                events, self.ARTIFACT, provenance="auto"), expected)
        self.assertEqual(events, before)

    def test_recovery_between_invalid_notes_removes_missing_reason_preserving_order(self):
        malformed = [self.note([]), {"type": "note", "msg": "{"},
                    self.note([])]
        missing = malformed + [{"type": "status"}]
        self.assertEqual(self.check(missing), {
            "passed": False,
            "reasons": ["note payload must be an object",
                         "note is not JSON",
                         "note payload must be an object",
                         "missing delivery note"]})

        recovered = [malformed[0], self.good(), malformed[1], malformed[2],
                     {"type": "status"}]
        before = deepcopy(recovered)
        expected = {"passed": False,
                    "reasons": ["note payload must be an object",
                                 "note is not JSON",
                                 "note payload must be an object"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(recovered)), expected)
        self.assertEqual(recovered, before)

    def test_recovery_then_unknown_events_and_payload_errors_omit_missing_reason(self):
        malformed = [self.note([]), {"type": "note", "msg": "{"},
                    self.note([])]
        without_recovery = [malformed[0], {"type": "status"},
                            malformed[1], {"type": "claim"}, malformed[2]]
        self.assertEqual(self.check(without_recovery), {
            "passed": False,
            "reasons": ["note payload must be an object",
                         "note is not JSON",
                         "note payload must be an object",
                         "missing delivery note"]})

        recovered = [malformed[0], {"type": "status"}, self.good(),
                     malformed[1], {"type": "claim"}, malformed[2],
                     {"type": "status"}]
        before = deepcopy(recovered)
        expected = {"passed": False,
                    "reasons": ["note payload must be an object",
                                 "note is not JSON",
                                 "note payload must be an object"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(recovered)), expected)
        self.assertEqual(recovered, before)

    def test_second_valid_recovery_overrides_mismatch_around_unknown_payload(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        events = [mismatch, {"type": "status"}, self.good(),
                  {"type": "claim"}, mismatch, {"type": "status"}]
        self.assertEqual(self.check(events), {
            "passed": False,
            "reasons": ["source mismatch", "artifact mismatch"]})

        recovered = events + [self.good(), {"type": "status"}, self.note([])]
        before = deepcopy(recovered)
        expected = {"passed": False,
                    "reasons": ["note payload must be an object"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(recovered)), expected)
        self.assertEqual(recovered, before)

    def test_recovery_then_late_fields_unknowns_and_interrupt_keep_latest_order(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        late_invalid = self.note({"source": "  ",
                                  "artifact": {"path": ""}})
        prefix = [mismatch, self.good(), {"type": "status"},
                  {"type": "claim"}, late_invalid,
                  {"type": "status"}, {"type": "claim"}]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "invalid events",
                                 "source mismatch",
                                 "artifact mismatch"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(self.check(interrupted()), expected)
        self.assertEqual(prefix, before)

    def test_field_errors_recovery_then_mismatch_payload_and_interrupt_keep_order(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        prefix = [invalid, self.good(), {"type": "status"}, mismatch,
                  {"type": "claim"}, {"type": "note", "msg": "{"}]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "invalid events",
                                 "source mismatch",
                                 "artifact mismatch"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(self.check(interrupted()), expected)
        self.assertEqual(prefix, before)

    def test_mismatch_recovery_repeated_fields_and_payload_failures_keep_order(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        first_invalid = self.note({"source": "  ",
                                   "artifact": {"path": ""}})
        second_invalid = self.note({"source": 7, "artifact": None})
        prefix = [mismatch, self.good(), first_invalid, {"type": "status"},
                  {"type": "note", "msg": "{"}, second_invalid,
                  {"type": "claim"}, {"type": "note", "msg": "{"}]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "invalid events",
                                 "source mismatch",
                                 "artifact mismatch"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(self.check(interrupted()), expected)
        self.assertEqual(prefix, before)

    def test_multiple_mismatch_recoveries_latest_note_overrides_without_interrupt(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch_one = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        mismatch_two = self.note({
            "source": "other",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        events = [mismatch_one, self.good(), invalid, mismatch_two,
                  {"type": "status"}, {"type": "note", "msg": "{"}]
        before = deepcopy(events)
        self.assertEqual(self.check(events), {
            "passed": False,
            "reasons": ["invalid note source",
                         "invalid note artifact", "note is not JSON",
                         "source mismatch", "artifact mismatch"]})
        self.assertEqual(events, before)

        recovered = events + [self.good(), {"type": "claim"}]
        recovered_before = deepcopy(recovered)
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(recovered)), expected)
        self.assertEqual(recovered, recovered_before)

    def test_final_recovery_then_late_fields_unknowns_interrupt_preserve_history(self):
        alternate = self.root / "alternate.html"
        alternate.write_bytes(self.artifact_bytes)
        first_invalid = self.note({"source": "  ",
                                   "artifact": {"path": ""}})
        mismatch = self.note({
            "source": "reviewer",
            "artifact": {"path": f"{self.relative_root}/alternate.html",
                         "format": "html",
                         "bytes_written": len(self.artifact_bytes)}})
        second_invalid = self.note({"source": 7, "artifact": None})
        prefix = [first_invalid, {"type": "note", "msg": "{"}, mismatch,
                  self.good(), {"type": "status"}, self.good(),
                  second_invalid, {"type": "claim"},
                  {"type": "status"}]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "invalid note source",
                                 "invalid note artifact",
                                 "invalid events",
                                 "source mismatch",
                                 "artifact mismatch"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(self.check(interrupted()), expected)
        self.assertEqual(prefix, before)

    def test_late_fields_recovery_then_payload_failure_interrupt_clears_mismatch(self):
        late_invalid = self.note({"source": "  ",
                                  "artifact": {"path": ""}})
        prefix = [self.good(), late_invalid, {"type": "status"},
                  self.good(), {"type": "claim"},
                  {"type": "note", "msg": "{"}]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "invalid events"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(self.check(interrupted()), expected)
        self.assertEqual(prefix, before)

    def test_payload_failure_recovery_late_fields_and_repeated_interrupt_keep_order(self):
        late_invalid = self.note({"source": "  ",
                                  "artifact": {"path": ""}})
        prefix = [{"type": "note", "msg": "{"}, self.good(),
                  late_invalid, {"type": "status"}, self.good(),
                  {"type": "claim"}]
        expected = {"passed": False,
                    "reasons": ["note is not JSON",
                                 "invalid note source",
                                 "invalid note artifact",
                                 "invalid events"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(self.check(interrupted()), expected)
        self.assertEqual(prefix, before)

    def test_repeated_payload_failures_and_recoveries_keep_history_without_interrupt(self):
        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        events = [{"type": "note", "msg": "{"}, self.good(),
                  self.note([]), {"type": "status"}, self.good(),
                  invalid, {"type": "claim"},
                  {"type": "note", "msg": "{"}]
        before = deepcopy(events)
        expected = {"passed": False,
                    "reasons": ["note is not JSON",
                                 "note payload must be an object",
                                 "invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "source mismatch",
                                 "artifact mismatch"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(events)), expected)
        self.assertEqual(events, before)

    def test_payload_failures_then_field_repair_and_late_mismatch_keep_order(self):
        alternate = self.root / "alternate-repair.html"
        alternate.write_bytes(self.artifact_bytes)
        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-repair.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        events = [{"type": "note", "msg": "{"}, self.note([]),
                  invalid, self.good(), {"type": "status"}, mismatch,
                  {"type": "note", "msg": "{"}]
        before = deepcopy(events)
        expected = {"passed": False,
                    "reasons": ["note is not JSON",
                                 "note payload must be an object",
                                 "invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "source mismatch",
                                 "artifact mismatch"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(events)), expected)
        self.assertEqual(events, before)

    def test_late_mismatch_field_repair_and_repeated_payload_errors_converge(self):
        alternate = self.root / "alternate-converge.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-converge.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        events = [mismatch, self.good(),
                  {"type": "note", "msg": "{"}, self.note([]),
                  invalid, self.good(), mismatch,
                  {"type": "note", "msg": "{"}, self.note([])]
        before = deepcopy(events)
        expected = {"passed": False,
                    "reasons": ["note is not JSON",
                                 "note payload must be an object",
                                 "invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "note payload must be an object",
                                 "source mismatch",
                                 "artifact mismatch"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(events)), expected)
        self.assertEqual(events, before)

    def test_final_valid_note_clears_late_mismatch_and_keeps_payload_history(self):
        alternate = self.root / "alternate-final.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-final.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        events = [{"type": "note", "msg": "{"}, self.note([]),
                  {"type": "status"}, mismatch, self.good()]
        before = deepcopy(events)
        expected = {"passed": False,
                    "reasons": ["note is not JSON",
                                 "note payload must be an object"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(events)), expected)
        self.assertEqual(events, before)

    def test_final_recovery_then_late_fields_and_payload_reject_latest_note(self):
        alternate = self.root / "alternate-late-fields.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-late-fields.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        events = [mismatch, self.good(), invalid,
                  {"type": "note", "msg": "{"}, self.note([])]
        before = deepcopy(events)
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "note payload must be an object",
                                 "source mismatch",
                                 "artifact mismatch"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(events)), expected)
        self.assertEqual(events, before)

    def test_field_mismatch_then_final_recovery_keeps_repeated_payload_history(self):
        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        events = [invalid, {"type": "note", "msg": "{"},
                  self.note([]), {"type": "status"}, self.good()]
        before = deepcopy(events)
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "note payload must be an object"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(events)), expected)
        self.assertEqual(events, before)

    def test_final_recovery_then_repeated_fields_payloads_unknowns_keep_order(self):
        first_invalid = self.note({"source": "  ",
                                   "artifact": {"path": ""}})
        second_invalid = self.note({"source": "  ",
                                    "artifact": {"path": ""}})
        events = [first_invalid, {"type": "note", "msg": "{"},
                  self.note([]), self.good(), {"type": "status"},
                  second_invalid, {"type": "note", "msg": "{"},
                  self.note([])]
        before = deepcopy(events)
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "note payload must be an object",
                                 "invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "note payload must be an object",
                                 "source mismatch",
                                 "artifact mismatch"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(events)), expected)
        self.assertEqual(events, before)

    def test_repeated_field_errors_then_final_valid_note_preserves_all_history(self):
        first_invalid = self.note({"source": "  ",
                                   "artifact": {"path": ""}})
        second_invalid = self.note({"source": "  ",
                                    "artifact": {"path": ""}})
        events = [first_invalid, {"type": "note", "msg": "{"},
                  self.note([]), {"type": "status"}, second_invalid,
                  {"type": "note", "msg": "{"}, self.note([]),
                  self.good()]
        before = deepcopy(events)
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "note payload must be an object",
                                 "invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "note payload must be an object"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(events)), expected)
        self.assertEqual(events, before)

    def test_complete_history_then_mismatch_recovery_and_payload_errors_converge(self):
        alternate = self.root / "alternate-history.html"
        alternate.write_bytes(self.artifact_bytes)
        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-history.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        events = [invalid, {"type": "note", "msg": "{"}, self.note([]),
                  self.good(), mismatch, {"type": "status"},
                  {"type": "note", "msg": "{"}, self.note([]),
                  self.good()]
        before = deepcopy(events)
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "note payload must be an object",
                                 "note is not JSON",
                                 "note payload must be an object"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(events)), expected)
        self.assertEqual(events, before)

    def test_complete_history_late_fields_final_recovery_and_interrupt_keep_order(self):
        first_invalid = self.note({"source": "  ",
                                   "artifact": {"path": ""}})
        second_invalid = self.note({"source": "  ",
                                    "artifact": {"path": ""}})
        prefix = [first_invalid, {"type": "note", "msg": "{"},
                 self.note([]), self.good(), {"type": "status"},
                 second_invalid, {"type": "note", "msg": "{"},
                 self.note([]), self.good()]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "note payload must be an object",
                                 "invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "note payload must be an object",
                                 "invalid events"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(self.check(interrupted()), expected)
        self.assertEqual(prefix, before)

    def test_interrupt_before_and_after_mismatch_recovery_keep_reason_order(self):
        alternate = self.root / "alternate-interrupt.html"
        alternate.write_bytes(self.artifact_bytes)
        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-interrupt.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        base = [invalid, {"type": "note", "msg": "{"},
               self.note([]), self.good(), mismatch]
        cases = ((base, ["invalid note source", "invalid note artifact",
                         "note is not JSON", "note payload must be an object",
                         "invalid events", "source mismatch",
                         "artifact mismatch"]),
                 (base + [self.good()],
                  ["invalid note source", "invalid note artifact",
                   "note is not JSON", "note payload must be an object",
                   "invalid events"]))
        for prefix, reasons in cases:
            def interrupted(prefix=prefix):
                yield from prefix
                raise OSError("event stream interrupted")

            before = deepcopy(prefix)
            expected = {"passed": False, "reasons": reasons}
            for _ in range(2):
                self.assertEqual(self.check(interrupted()), expected)
            self.assertEqual(prefix, before)

    def test_interrupt_then_recovery_and_multiple_mismatch_calls_are_stateless(self):
        alternate1 = self.root / "alternate-state-1.html"
        alternate2 = self.root / "alternate-state-2.html"
        alternate1.write_bytes(self.artifact_bytes)
        alternate2.write_bytes(self.artifact_bytes)
        mismatch1 = self.note({"source": "reviewer",
                               "artifact": {
                                   "path": f"{self.relative_root}/alternate-state-1.html",
                                   "format": "html",
                                   "bytes_written": len(self.artifact_bytes)}})
        mismatch2 = self.note({"source": "reviewer",
                               "artifact": {
                                   "path": f"{self.relative_root}/alternate-state-2.html",
                                   "format": "html",
                                   "bytes_written": len(self.artifact_bytes)}})
        prefix = [self.good(), mismatch1]

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        interrupted_before = deepcopy(prefix)
        interrupted_result = {"passed": False,
                              "reasons": ["invalid events",
                                           "source mismatch",
                                           "artifact mismatch"]}
        for _ in range(2):
            self.assertEqual(self.check(interrupted()), interrupted_result)
        self.assertEqual(prefix, interrupted_before)

        recovered = prefix + [self.good(), mismatch2, self.good()]
        recovered_before = deepcopy(recovered)
        self.assertEqual(self.check(iter(recovered)), {"passed": True,
                                                        "reasons": []})
        self.assertEqual(recovered, recovered_before)

    def test_recovered_call_then_late_payload_fields_interrupt_order_isolated(self):
        alternate = self.root / "alternate-isolated.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-isolated.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        recovered = [self.good(), mismatch, self.good()]
        recovered_before = deepcopy(recovered)
        self.assertEqual(self.check(iter(recovered)), {"passed": True,
                                                        "reasons": []})
        self.assertEqual(recovered, recovered_before)

        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        prefix = [self.good(), invalid, {"type": "note", "msg": "{"},
                 self.note([])]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "note payload must be an object",
                                 "invalid events",
                                 "source mismatch",
                                 "artifact mismatch"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(self.check(interrupted()), expected)
        self.assertEqual(prefix, before)

    def test_multiple_independent_recoveries_and_interrupts_keep_latest_note_isolated(self):
        alternate1 = self.root / "alternate-independent-1.html"
        alternate2 = self.root / "alternate-independent-2.html"
        alternate1.write_bytes(self.artifact_bytes)
        alternate2.write_bytes(self.artifact_bytes)
        mismatch1 = self.note({"source": "reviewer",
                               "artifact": {
                                   "path": f"{self.relative_root}/alternate-independent-1.html",
                                   "format": "html",
                                   "bytes_written": len(self.artifact_bytes)}})
        mismatch2 = self.note({"source": "reviewer",
                               "artifact": {
                                   "path": f"{self.relative_root}/alternate-independent-2.html",
                                   "format": "html",
                                   "bytes_written": len(self.artifact_bytes)}})
        first = [self.good(), mismatch1, self.good()]
        first_before = deepcopy(first)
        self.assertEqual(self.check(iter(first)), {"passed": True,
                                                    "reasons": []})
        self.assertEqual(first, first_before)

        prefix = [self.good(), mismatch2, {"type": "note", "msg": "{"}]
        expected = {"passed": False,
                    "reasons": ["note is not JSON", "invalid events",
                                 "source mismatch", "artifact mismatch"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        prefix_before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(self.check(interrupted()), expected)
        self.assertEqual(prefix, prefix_before)

        third = [self.good(), mismatch2, self.good()]
        third_before = deepcopy(third)
        self.assertEqual(self.check(iter(third)), {"passed": True,
                                                    "reasons": []})
        self.assertEqual(third, third_before)

    def test_independent_error_histories_do_not_leak_and_order_stays_stable(self):
        alternate = self.root / "alternate-history-isolation.html"
        alternate.write_bytes(self.artifact_bytes)
        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        failed = [invalid, {"type": "note", "msg": "{"},
                  self.note([]), self.good()]
        failed_before = deepcopy(failed)
        failed_result = {"passed": False,
                         "reasons": ["invalid note source",
                                      "invalid note artifact",
                                      "note is not JSON",
                                      "note payload must be an object"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(failed)), failed_result)
        self.assertEqual(failed, failed_before)

        clean = [self.good()]
        clean_before = deepcopy(clean)
        self.assertEqual(self.check(iter(clean)), {"passed": True,
                                                   "reasons": []})
        self.assertEqual(clean, clean_before)

        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-history-isolation.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        failed_again = [self.good(), mismatch,
                        {"type": "note", "msg": "{"}]
        failed_again_before = deepcopy(failed_again)
        failed_again_result = {"passed": False,
                               "reasons": ["note is not JSON",
                                            "source mismatch",
                                            "artifact mismatch"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(failed_again)), failed_again_result)
        self.assertEqual(failed_again, failed_again_before)

    def test_independent_unknown_interrupt_and_final_recovery_isolation(self):
        alternate = self.root / "alternate-unknown-isolation.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-unknown-isolation.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        prefix = [self.good(), {"type": "status"}, mismatch,
                  {"type": "claim"}]
        expected = {"passed": False,
                    "reasons": ["invalid events",
                                 "source mismatch",
                                 "artifact mismatch"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(self.check(interrupted()), expected)
        self.assertEqual(prefix, before)

        recovered = prefix + [self.good()]
        recovered_before = deepcopy(recovered)
        self.assertEqual(self.check(iter(recovered)), {"passed": True,
                                                        "reasons": []})
        self.assertEqual(recovered, recovered_before)

    def test_unknown_events_with_payload_fields_keep_independent_order(self):
        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        recovered = [{"type": "status"}, invalid,
                     {"type": "claim"},
                     {"type": "note", "msg": "{"},
                     self.note([]), self.good()]
        recovered_before = deepcopy(recovered)
        recovered_result = {"passed": False,
                            "reasons": ["invalid note source",
                                         "invalid note artifact",
                                         "note is not JSON",
                                         "note payload must be an object"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(recovered)), recovered_result)
        self.assertEqual(recovered, recovered_before)

        latest = [self.good(), {"type": "status"}, invalid,
                  {"type": "claim"},
                  {"type": "note", "msg": "{"}]
        latest_before = deepcopy(latest)
        latest_result = {"passed": False,
                         "reasons": ["invalid note source",
                                      "invalid note artifact",
                                      "note is not JSON",
                                      "source mismatch",
                                      "artifact mismatch"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(latest)), latest_result)
        self.assertEqual(latest, latest_before)

    def test_unknown_payload_fields_interrupt_then_recovery_keep_combined_order(self):
        alternate = self.root / "alternate-combined-isolation.html"
        alternate.write_bytes(self.artifact_bytes)
        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-combined-isolation.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        prefix = [{"type": "status"}, invalid,
                  {"type": "note", "msg": "{"},
                  {"type": "claim"}, self.note([]), mismatch]
        interrupted_expected = {"passed": False,
                                "reasons": ["invalid note source",
                                             "invalid note artifact",
                                             "note is not JSON",
                                             "note payload must be an object",
                                             "invalid events",
                                             "source mismatch",
                                             "artifact mismatch"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(self.check(interrupted()), interrupted_expected)
        self.assertEqual(prefix, before)

        recovered = prefix + [self.good()]
        recovered_before = deepcopy(recovered)
        self.assertEqual(self.check(iter(recovered)), {"passed": False,
                                                        "reasons": ["invalid note source",
                                                                     "invalid note artifact",
                                                                     "note is not JSON",
                                                                     "note payload must be an object"]})
        self.assertEqual(recovered, recovered_before)

    def test_combined_errors_then_final_note_and_clean_call_converge(self):
        alternate = self.root / "alternate-converge-clean.html"
        alternate.write_bytes(self.artifact_bytes)
        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-converge-clean.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        failed = [{"type": "status"}, invalid,
                  {"type": "note", "msg": "{"},
                  self.note([]), mismatch]
        failed_before = deepcopy(failed)
        failed_result = {"passed": False,
                         "reasons": ["invalid note source",
                                      "invalid note artifact",
                                      "note is not JSON",
                                      "note payload must be an object",
                                      "source mismatch",
                                      "artifact mismatch"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(failed)), failed_result)
        self.assertEqual(failed, failed_before)

        recovered = failed + [self.good()]
        recovered_before = deepcopy(recovered)
        self.assertEqual(self.check(iter(recovered)), {"passed": False,
                                                        "reasons": ["invalid note source",
                                                                     "invalid note artifact",
                                                                     "note is not JSON",
                                                                     "note payload must be an object"]})
        self.assertEqual(recovered, recovered_before)

        clean = [self.good()]
        clean_before = deepcopy(clean)
        self.assertEqual(self.check(iter(clean)), {"passed": True,
                                                   "reasons": []})
        self.assertEqual(clean, clean_before)

    def test_recovered_combined_errors_then_late_failure_and_interrupt_stable(self):
        alternate = self.root / "alternate-late-failure.html"
        alternate.write_bytes(self.artifact_bytes)
        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-late-failure.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        late_invalid = self.note({"source": "  ",
                                  "artifact": {"path": ""}})
        prefix = [invalid, {"type": "note", "msg": "{"},
                 self.note([]), self.good(), mismatch, self.good(),
                 {"type": "status"}, late_invalid,
                 {"type": "note", "msg": "{"}, self.note([])]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "note payload must be an object",
                                 "invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "note payload must be an object",
                                 "invalid events",
                                 "source mismatch",
                                 "artifact mismatch"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(self.check(interrupted()), expected)
        self.assertEqual(prefix, before)

    def test_combined_history_late_failure_then_final_note_clears_mismatch(self):
        alternate = self.root / "alternate-final-combined.html"
        alternate.write_bytes(self.artifact_bytes)
        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-final-combined.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        events = [invalid, {"type": "note", "msg": "{"},
                  self.note([]), self.good(), mismatch,
                  {"type": "status"}, invalid,
                  {"type": "note", "msg": "{"}, self.note([]),
                  self.good()]
        before = deepcopy(events)
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "note payload must be an object",
                                 "invalid note source",
                                 "invalid note artifact",
                                 "note is not JSON",
                                 "note payload must be an object"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(events)), expected)
        self.assertEqual(events, before)

    def test_final_recovery_then_independent_interrupt_mismatch_isolation(self):
        alternate = self.root / "alternate-final-isolated.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-final-isolated.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        first = [self.good(), mismatch, self.good()]
        first_before = deepcopy(first)
        self.assertEqual(self.check(iter(first)), {"passed": True,
                                                    "reasons": []})
        self.assertEqual(first, first_before)

        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        prefix = [self.good(), mismatch, self.good(),
                  {"type": "status"}, invalid]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "invalid events",
                                 "source mismatch",
                                 "artifact mismatch"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(self.check(interrupted()), expected)
        self.assertEqual(prefix, before)

        clean = [self.good()]
        clean_before = deepcopy(clean)
        self.assertEqual(self.check(iter(clean)), {"passed": True,
                                                   "reasons": []})
        self.assertEqual(clean, clean_before)

    def test_independent_repeated_mismatch_final_recovery_payload_isolation(self):
        alternate1 = self.root / "alternate-repeat-1.html"
        alternate2 = self.root / "alternate-repeat-2.html"
        alternate1.write_bytes(self.artifact_bytes)
        alternate2.write_bytes(self.artifact_bytes)
        mismatch1 = self.note({"source": "reviewer",
                               "artifact": {
                                   "path": f"{self.relative_root}/alternate-repeat-1.html",
                                   "format": "html",
                                   "bytes_written": len(self.artifact_bytes)}})
        mismatch2 = self.note({"source": "reviewer",
                               "artifact": {
                                   "path": f"{self.relative_root}/alternate-repeat-2.html",
                                   "format": "html",
                                   "bytes_written": len(self.artifact_bytes)}})
        failed = [self.good(), mismatch1,
                  {"type": "note", "msg": "{"}, self.note([]), mismatch2]
        failed_before = deepcopy(failed)
        failed_result = {"passed": False,
                         "reasons": ["note is not JSON",
                                      "note payload must be an object",
                                      "source mismatch",
                                      "artifact mismatch"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(failed)), failed_result)
        self.assertEqual(failed, failed_before)

        recovered = failed + [self.good()]
        recovered_before = deepcopy(recovered)
        self.assertEqual(self.check(iter(recovered)), {"passed": False,
                                                        "reasons": ["note is not JSON",
                                                                     "note payload must be an object"]})
        self.assertEqual(recovered, recovered_before)

        clean = [self.good()]
        clean_before = deepcopy(clean)
        self.assertEqual(self.check(iter(clean)), {"passed": True,
                                                   "reasons": []})
        self.assertEqual(clean, clean_before)

    def test_independent_repeated_mismatch_fields_interrupt_and_recovery_order(self):
        alternate1 = self.root / "alternate-fields-1.html"
        alternate2 = self.root / "alternate-fields-2.html"
        alternate1.write_bytes(self.artifact_bytes)
        alternate2.write_bytes(self.artifact_bytes)
        mismatch1 = self.note({"source": "reviewer",
                               "artifact": {
                                   "path": f"{self.relative_root}/alternate-fields-1.html",
                                   "format": "html",
                                   "bytes_written": len(self.artifact_bytes)}})
        mismatch2 = self.note({"source": "reviewer",
                               "artifact": {
                                   "path": f"{self.relative_root}/alternate-fields-2.html",
                                   "format": "html",
                                   "bytes_written": len(self.artifact_bytes)}})
        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        prefix = [self.good(), mismatch1, invalid, mismatch2,
                  {"type": "status"}]
        expected = {"passed": False,
                    "reasons": ["invalid note source",
                                 "invalid note artifact",
                                 "invalid events",
                                 "source mismatch",
                                 "artifact mismatch"]}

        def interrupted():
            yield from prefix
            raise OSError("event stream interrupted")

        before = deepcopy(prefix)
        for _ in range(2):
            self.assertEqual(self.check(interrupted()), expected)
        self.assertEqual(prefix, before)

        recovered = prefix + [self.good()]
        recovered_before = deepcopy(recovered)
        self.assertEqual(self.check(iter(recovered)), {"passed": False,
                                                        "reasons": ["invalid note source",
                                                                     "invalid note artifact"]})
        self.assertEqual(recovered, recovered_before)

    def test_late_malformed_payload_survives_recovery_and_independent_reset(self):
        alternate = self.root / "alternate-late-malformed.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-late-malformed.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        malformed = {"type": "note", "msg": "{"}
        recovered = [self.good(), mismatch, malformed, self.good()]
        before = deepcopy(recovered)
        expected = {"passed": False, "reasons": ["note is not JSON"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(recovered)), expected)
        self.assertEqual(recovered, before)

        late_failure = recovered + [mismatch]
        late_before = deepcopy(late_failure)
        self.assertEqual(self.check(iter(late_failure)), {"passed": False,
                                                          "reasons": ["note is not JSON",
                                                                       "source mismatch",
                                                                       "artifact mismatch"]})
        self.assertEqual(late_failure, late_before)

        def interrupted():
            yield from late_failure
            raise OSError("event stream interrupted")

        self.assertEqual(self.check(interrupted()), {"passed": False,
                                                      "reasons": ["note is not JSON",
                                                                   "invalid events",
                                                                   "source mismatch",
                                                                   "artifact mismatch"]})
        self.assertEqual(self.check([self.good()]), {"passed": True,
                                                      "reasons": []})

    def test_interleaved_recoveries_retain_parse_history_across_late_mismatch(self):
        alternate = self.root / "alternate-interleaved-history.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-interleaved-history.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        malformed_json = {"type": "note", "msg": "{"}
        nonobject = self.note([])
        history = [self.good(), mismatch, malformed_json, self.good(),
                   nonobject, self.good()]
        before = deepcopy(history)
        parse_only = {"passed": False,
                      "reasons": ["note is not JSON",
                                   "note payload must be an object"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(history)), parse_only)
        self.assertEqual(history, before)

        late_mismatch = history + [mismatch]
        late_before = deepcopy(late_mismatch)
        self.assertEqual(self.check(iter(late_mismatch)), {"passed": False,
                                                            "reasons": ["note is not JSON",
                                                                         "note payload must be an object",
                                                                         "source mismatch",
                                                                         "artifact mismatch"]})
        self.assertEqual(late_mismatch, late_before)

        def interrupted():
            yield from late_mismatch
            raise OSError("blackboard stream interrupted")

        self.assertEqual(self.check(interrupted()), {"passed": False,
                                                      "reasons": ["note is not JSON",
                                                                   "note payload must be an object",
                                                                   "invalid events",
                                                                   "source mismatch",
                                                                   "artifact mismatch"]})
        self.assertEqual(self.check([self.good()]), {"passed": True,
                                                      "reasons": []})

    def test_interleaved_field_and_parse_errors_keep_latest_valid_note_selection(self):
        alternate = self.root / "alternate-field-parse-history.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-field-parse-history.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        malformed_json = {"type": "note", "msg": "{"}
        invalid_fields = self.note({"source": "  ",
                                    "artifact": {"path": ""}})
        history = [self.good(), mismatch, malformed_json, invalid_fields, self.good()]
        before = deepcopy(history)
        reasons = ["note is not JSON", "invalid note source",
                   "invalid note artifact"]
        self.assertEqual(self.check(iter(history)), {"passed": False,
                                                      "reasons": reasons})
        self.assertEqual(history, before)

        late_mismatch = history + [mismatch]
        late_before = deepcopy(late_mismatch)
        self.assertEqual(self.check(iter(late_mismatch)), {"passed": False,
                                                            "reasons": reasons +
                                                            ["source mismatch",
                                                             "artifact mismatch"]})
        self.assertEqual(late_mismatch, late_before)

        def interrupted():
            yield from late_mismatch
            raise OSError("blackboard stream interrupted")

        self.assertEqual(self.check(interrupted()), {"passed": False,
                                                      "reasons": reasons +
                                                      ["invalid events",
                                                       "source mismatch",
                                                       "artifact mismatch"]})
        self.assertEqual(self.check([self.good()]), {"passed": True,
                                                      "reasons": []})

    def test_unrelated_tail_cannot_replace_latest_delivery_before_or_after_recovery(self):
        mismatch = self.note({"source": "reviewer",
                              "artifact": dict(self.ARTIFACT)})
        tail = [{"type": "status", "msg": self.good()["msg"],
                 "source": "auto", "artifact": dict(self.ARTIFACT)},
                self.note({"metadata": {"source": "reviewer",
                                        "artifact": {"path": ""}}}),
                {"type": "progress", "msg": "{unfinished"}]
        for recovered in (False, True):
            with self.subTest(recovered=recovered):
                events = ([self.good(), mismatch] +
                          ([self.good()] if recovered else []) + tail)
                before = deepcopy((events, self.ARTIFACT))
                reasons = [] if recovered else ["source mismatch"]
                for _ in range(2):
                    self.assertEqual(self.check(iter(events)),
                                     {"passed": recovered, "reasons": reasons})

                def interrupted():
                    yield from events
                    raise OSError("blackboard stream interrupted")

                self.assertEqual(self.check(interrupted()), {
                    "passed": False, "reasons": ["invalid events"] + reasons})
                self.assertEqual((events, self.ARTIFACT), before)
        self.assertEqual(self.check([self.good()]), {"passed": True, "reasons": []})

    def test_unknown_malicious_fields_between_real_notes_are_ignored(self):
        alternate = self.root / "alternate-unknown-malicious.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-unknown-malicious.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        unknowns = [
            {"type": "status", "source": "reviewer",
             "artifact": {"path": "../outside.html"},
             "msg": "{malformed"},
            {"type": "claim", "source": None,
             "artifact": None, "msg": ["not", "json"]},
        ]
        history = [mismatch, unknowns[0], self.good(), unknowns[1]]
        before = deepcopy(history)
        self.assertEqual(self.check(iter(history)), {"passed": True,
                                                      "reasons": []})
        self.assertEqual(history, before)

        late_mismatch = history + [mismatch]
        late_before = deepcopy(late_mismatch)
        mismatch_result = {"passed": False,
                           "reasons": ["source mismatch",
                                        "artifact mismatch"]}
        self.assertEqual(self.check(iter(late_mismatch)), mismatch_result)
        self.assertEqual(late_mismatch, late_before)

        def interrupted():
            yield from late_mismatch
            raise OSError("blackboard stream interrupted")

        self.assertEqual(self.check(interrupted()), {"passed": False,
                                                      "reasons": ["invalid events",
                                                                   "source mismatch",
                                                                   "artifact mismatch"]})
        self.assertEqual(self.check([self.good()]), {"passed": True,
                                                      "reasons": []})

    def test_unknown_events_do_not_break_repeated_valid_note_convergence(self):
        alternate1 = self.root / "alternate-repeat-unknown-1.html"
        alternate2 = self.root / "alternate-repeat-unknown-2.html"
        alternate1.write_bytes(self.artifact_bytes)
        alternate2.write_bytes(self.artifact_bytes)
        mismatch1 = self.note({"source": "reviewer",
                               "artifact": {
                                   "path": f"{self.relative_root}/alternate-repeat-unknown-1.html",
                                   "format": "html",
                                   "bytes_written": len(self.artifact_bytes)}})
        mismatch2 = self.note({"source": "reviewer",
                               "artifact": {
                                   "path": f"{self.relative_root}/alternate-repeat-unknown-2.html",
                                   "format": "html",
                                   "bytes_written": len(self.artifact_bytes)}})
        unknown = {"type": "status", "source": "reviewer",
                   "artifact": {"path": "../outside.html"},
                   "msg": "{ignored"}
        history = [mismatch1, unknown, self.good(), mismatch2,
                   {"type": "claim", "msg": None}, self.good(), unknown]
        before = deepcopy(history)
        for _ in range(2):
            self.assertEqual(self.check(iter(history)), {"passed": True,
                                                          "reasons": []})
        self.assertEqual(history, before)

        failed = history + [mismatch1]
        failed_before = deepcopy(failed)
        mismatch_result = {"passed": False,
                           "reasons": ["source mismatch",
                                        "artifact mismatch"]}
        self.assertEqual(self.check(iter(failed)), mismatch_result)
        self.assertEqual(failed, failed_before)

        def interrupted():
            yield from failed
            raise OSError("blackboard stream interrupted")

        self.assertEqual(self.check(interrupted()), {"passed": False,
                                                      "reasons": ["invalid events",
                                                                   "source mismatch",
                                                                   "artifact mismatch"]})
        recovered = failed + [self.good(), unknown]
        recovered_before = deepcopy(recovered)
        self.assertEqual(self.check(iter(recovered)), {"passed": True,
                                                        "reasons": []})
        self.assertEqual(recovered, recovered_before)

    def test_unknown_tail_with_malformed_note_preserves_reason_order(self):
        alternate = self.root / "alternate-unknown-malformed-tail.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-unknown-malformed-tail.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        unknown = {"type": "status", "source": "reviewer",
                   "artifact": {"path": "../outside.html"},
                   "msg": "{ignored"}
        malformed = {"type": "note", "msg": "{"}
        history = [mismatch, unknown, self.good(), malformed, unknown]
        before = deepcopy(history)
        parse_only = {"passed": False,
                      "reasons": ["note is not JSON"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(history)), parse_only)
        self.assertEqual(history, before)

        late_mismatch = history + [mismatch, unknown]
        late_before = deepcopy(late_mismatch)
        mismatch_result = {"passed": False,
                           "reasons": ["note is not JSON",
                                        "source mismatch",
                                        "artifact mismatch"]}
        self.assertEqual(self.check(iter(late_mismatch)), mismatch_result)
        self.assertEqual(late_mismatch, late_before)

        def interrupted():
            yield from late_mismatch
            raise OSError("blackboard stream interrupted")

        self.assertEqual(self.check(interrupted()), {"passed": False,
                                                      "reasons": ["note is not JSON",
                                                                   "invalid events",
                                                                   "source mismatch",
                                                                   "artifact mismatch"]})
        self.assertEqual(self.check([self.good(), unknown]), {"passed": True,
                                                               "reasons": []})

    def test_multiple_malformed_notes_count_through_unknown_tail_and_recovery(self):
        alternate = self.root / "alternate-multiple-malformed-tail.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-multiple-malformed-tail.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        malformed_json = {"type": "note", "msg": "{"}
        nonobject = self.note([])
        unknown = {"type": "status", "source": "reviewer",
                   "artifact": {"path": "../outside.html"},
                   "msg": "{ignored"}
        history = [self.good(), malformed_json, unknown, nonobject,
                   self.good(), unknown]
        before = deepcopy(history)
        parse_reasons = ["note is not JSON",
                         "note payload must be an object"]
        expected = {"passed": False, "reasons": parse_reasons}
        for _ in range(2):
            self.assertEqual(self.check(iter(history)), expected)
        self.assertEqual(history, before)

        failed = history + [mismatch, unknown]
        failed_before = deepcopy(failed)
        self.assertEqual(self.check(iter(failed)), {"passed": False,
                                                     "reasons": parse_reasons +
                                                     ["source mismatch",
                                                      "artifact mismatch"]})
        self.assertEqual(failed, failed_before)

        def interrupted():
            yield from failed
            raise OSError("blackboard stream interrupted")

        self.assertEqual(self.check(interrupted()), {"passed": False,
                                                      "reasons": parse_reasons +
                                                      ["invalid events",
                                                       "source mismatch",
                                                       "artifact mismatch"]})
        recovered = failed + [self.good(), unknown]
        recovered_before = deepcopy(recovered)
        self.assertEqual(self.check(iter(recovered)), expected)
        self.assertEqual(recovered, recovered_before)

    def test_reused_malformed_and_recovery_note_objects_remain_immutable(self):
        alternate = self.root / "alternate-reused-note-objects.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-reused-note-objects.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        malformed = {"type": "note", "msg": "{"}
        recovery = self.good()
        history = [mismatch, malformed, recovery, malformed, recovery]
        before = deepcopy(history)
        expected = {"passed": False,
                    "reasons": ["note is not JSON",
                                 "note is not JSON"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(history)), expected)
        self.assertEqual(history, before)
        self.assertIs(history[1], history[3])
        self.assertIs(history[2], history[4])

        late_mismatch = history + [mismatch]
        late_before = deepcopy(late_mismatch)
        self.assertEqual(self.check(iter(late_mismatch)), {"passed": False,
                                                            "reasons": expected["reasons"] +
                                                            ["source mismatch",
                                                             "artifact mismatch"]})
        self.assertEqual(late_mismatch, late_before)
        recovered = late_mismatch + [recovery]
        recovered_before = deepcopy(recovered)
        self.assertEqual(self.check(iter(recovered)), expected)
        self.assertEqual(recovered, recovered_before)
        self.assertIs(recovered[-1], recovery)

    def test_reused_objects_with_unknown_events_keep_interrupt_reason_order(self):
        alternate = self.root / "alternate-reused-interrupt-order.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-reused-interrupt-order.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        malformed = {"type": "note", "msg": "{"}
        recovery = self.good()
        unknown = {"type": "status", "source": "reviewer",
                   "artifact": {"path": "../outside.html"},
                   "msg": "{ignored"}
        history = [mismatch, unknown, malformed, recovery, unknown,
                   malformed, recovery, unknown]
        before = deepcopy(history)
        parse_reasons = ["note is not JSON", "note is not JSON"]
        self.assertEqual(self.check(iter(history)), {"passed": False,
                                                      "reasons": parse_reasons})
        self.assertEqual(history, before)
        self.assertIs(history[2], history[5])
        self.assertIs(history[3], history[6])

        failed = history + [mismatch, unknown]
        failed_before = deepcopy(failed)
        self.assertEqual(self.check(iter(failed)), {"passed": False,
                                                     "reasons": parse_reasons +
                                                     ["source mismatch",
                                                      "artifact mismatch"]})
        self.assertEqual(failed, failed_before)

        def interrupted():
            yield from failed
            raise OSError("blackboard stream interrupted")

        self.assertEqual(self.check(interrupted()), {"passed": False,
                                                      "reasons": parse_reasons +
                                                      ["invalid events",
                                                       "source mismatch",
                                                       "artifact mismatch"]})
        self.assertEqual(self.check([self.good(), unknown]), {"passed": True,
                                                               "reasons": []})

    def test_reused_malformed_objects_without_recovery_keep_missing_note_reason(self):
        malformed = {"type": "note", "msg": "{"}
        events = [malformed, malformed, {"type": "status"}]
        before = deepcopy(events)
        expected = {"passed": False,
                    "reasons": ["note is not JSON",
                                 "note is not JSON",
                                 "missing delivery note"]}
        for _ in range(2):
            self.assertEqual(self.check(iter(events)), expected)
        self.assertEqual(events, before)
        self.assertIs(events[0], events[1])

        def interrupted():
            yield from events
            raise OSError("blackboard stream interrupted")

        self.assertEqual(self.check(interrupted()), {"passed": False,
                                                      "reasons": ["note is not JSON",
                                                                   "note is not JSON",
                                                                   "invalid events",
                                                                   "missing delivery note"]})
        self.assertEqual(self.check([]), {"passed": False,
                                          "reasons": ["missing delivery note"]})
        self.assertEqual(self.check([self.good()]), {"passed": True,
                                                      "reasons": []})

    def test_reused_malformed_objects_isolate_invalid_artifact_and_provenance(self):
        malformed = {"type": "note", "msg": "{"}
        events = [malformed, malformed]
        invalid_artifact = dict(self.ARTIFACT, bytes_written=-1)
        before = deepcopy((events, invalid_artifact))
        parse_reasons = ["note is not JSON", "note is not JSON",
                         "missing delivery note"]
        for provenance in ("  ", None):
            with self.subTest(provenance=provenance):
                expected = {"passed": False,
                            "reasons": ["invalid provenance",
                                         "invalid artifact"] + parse_reasons}
                for _ in range(2):
                    self.assertEqual(verify_delivery_audit(
                        iter(events), invalid_artifact, provenance=provenance),
                        expected)
                self.assertEqual((events, invalid_artifact), before)

                def interrupted():
                    yield from events
                    raise OSError("blackboard stream interrupted")

                self.assertEqual(verify_delivery_audit(
                    interrupted(), invalid_artifact, provenance=provenance), {
                        "passed": False,
                        "reasons": ["invalid provenance",
                                     "invalid artifact",
                                     "note is not JSON",
                                     "note is not JSON",
                                     "invalid events",
                                     "missing delivery note"]})
        self.assertEqual((events, invalid_artifact), before)
        self.assertEqual(self.check([self.good()]), {"passed": True,
                                                      "reasons": []})

    def test_reused_payloads_with_invalid_provenance_keep_recovery_mismatch_isolated(self):
        alternate = self.root / "alternate-invalid-provenance-recovery.html"
        alternate.write_bytes(self.artifact_bytes)
        malformed = {"type": "note", "msg": "{"}
        recovery = self.good()
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-invalid-provenance-recovery.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        history = [malformed, recovery, malformed, recovery]
        before = deepcopy((history, self.ARTIFACT))
        persistent = {"invalid provenance", "note is not JSON"}
        expected = {"passed": False,
                    "reasons": ["invalid provenance",
                                 "note is not JSON",
                                 "note is not JSON",
                                 "source mismatch"]}
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                iter(history), self.ARTIFACT, provenance="  "), expected)
        self.assertEqual((history, self.ARTIFACT), before)

        failed = history + [mismatch]
        failed_before = deepcopy((failed, self.ARTIFACT))
        self.assertEqual(verify_delivery_audit(
            iter(failed), self.ARTIFACT, provenance="  "), {"passed": False,
                                                             "reasons": expected["reasons"] +
                                                             ["artifact mismatch"]})
        self.assertEqual((failed, self.ARTIFACT), failed_before)

        def interrupted():
            yield from failed
            raise OSError("blackboard stream interrupted")

        self.assertEqual(verify_delivery_audit(
            interrupted(), self.ARTIFACT, provenance="  "), {"passed": False,
                                                             "reasons": ["invalid provenance",
                                                                          "note is not JSON",
                                                                          "note is not JSON",
                                                                          "invalid events",
                                                                          "source mismatch",
                                                                          "artifact mismatch"]})
        recovered = failed + [recovery]
        recovered_before = deepcopy((recovered, self.ARTIFACT))
        self.assertEqual(verify_delivery_audit(
            iter(recovered), self.ARTIFACT, provenance="  "), expected)
        self.assertEqual((recovered, self.ARTIFACT), recovered_before)
        self.assertEqual(self.check([self.good()]), {"passed": True,
                                                      "reasons": []})

    def test_invalid_provenance_and_reused_invalid_source_keep_reason_order(self):
        alternate = self.root / "alternate-invalid-source-provenance.html"
        alternate.write_bytes(self.artifact_bytes)
        invalid = self.note({"source": "  ",
                             "artifact": {"path": ""}})
        recovery = self.good()
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-invalid-source-provenance.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        history = [invalid, recovery, invalid, recovery]
        before = deepcopy(history)
        base_reasons = ["invalid provenance",
                        "invalid note source", "invalid note artifact",
                        "invalid note source", "invalid note artifact",
                        "source mismatch"]
        expected = {"passed": False, "reasons": base_reasons}
        for _ in range(2):
            self.assertEqual(self.check(iter(history)),
                             {"passed": False,
                              "reasons": ["invalid note source",
                                           "invalid note artifact",
                                           "invalid note source",
                                           "invalid note artifact"]})
            self.assertEqual(verify_delivery_audit(
                iter(history), self.ARTIFACT, provenance="  "), expected)
        self.assertEqual(history, before)
        self.assertIs(history[0], history[2])
        self.assertIs(history[1], history[3])

        failed = history + [mismatch]
        failed_before = deepcopy(failed)
        self.assertEqual(verify_delivery_audit(
            iter(failed), self.ARTIFACT, provenance="  "), {"passed": False,
                                                             "reasons": base_reasons +
                                                             ["artifact mismatch"]})
        self.assertEqual(failed, failed_before)

        def interrupted():
            yield from failed
            raise OSError("blackboard stream interrupted")

        self.assertEqual(verify_delivery_audit(
            interrupted(), self.ARTIFACT, provenance="  "), {"passed": False,
                                                             "reasons": ["invalid provenance",
                                                                          "invalid note source",
                                                                          "invalid note artifact",
                                                                          "invalid note source",
                                                                          "invalid note artifact",
                                                                          "invalid events",
                                                                          "source mismatch",
                                                                          "artifact mismatch"]})
        recovered = failed + [recovery]
        recovered_before = deepcopy(recovered)
        self.assertEqual(verify_delivery_audit(
            iter(recovered), self.ARTIFACT, provenance="  "), expected)
        self.assertEqual(recovered, recovered_before)

    def test_invalid_provenance_repeated_mismatch_ignores_unknown_tail(self):
        alternate = self.root / "alternate-repeated-mismatch-unknown-tail.html"
        alternate.write_bytes(self.artifact_bytes)
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-repeated-mismatch-unknown-tail.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        recovery = self.good()
        unknown = {"type": "status", "source": "reviewer",
                   "artifact": {"path": "../outside.html"},
                   "msg": "{ignored"}
        history = [mismatch, unknown, mismatch, recovery, unknown,
                   recovery, unknown]
        before = deepcopy(history)
        stable = {"passed": False,
                  "reasons": ["invalid provenance",
                               "source mismatch"]}
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                iter(history), self.ARTIFACT, provenance="  "), stable)
        self.assertEqual(history, before)
        self.assertIs(history[0], history[2])
        self.assertIs(history[3], history[5])

        failed = history + [mismatch, unknown]
        failed_before = deepcopy(failed)
        self.assertEqual(verify_delivery_audit(
            iter(failed), self.ARTIFACT, provenance="  "), {"passed": False,
                                                             "reasons": ["invalid provenance",
                                                                          "source mismatch",
                                                                          "artifact mismatch"]})
        self.assertEqual(failed, failed_before)

        def interrupted():
            yield from failed
            raise OSError("blackboard stream interrupted")

        self.assertEqual(verify_delivery_audit(
            interrupted(), self.ARTIFACT, provenance="  "), {"passed": False,
                                                             "reasons": ["invalid provenance",
                                                                          "invalid events",
                                                                          "source mismatch",
                                                                          "artifact mismatch"]})
        recovered = failed + [recovery, unknown]
        recovered_before = deepcopy(recovered)
        self.assertEqual(verify_delivery_audit(
            iter(recovered), self.ARTIFACT, provenance="  "), stable)
        self.assertEqual(recovered, recovered_before)
        self.assertEqual(self.check([self.good(), unknown]), {"passed": True,
                                                               "reasons": []})

    def test_invalid_provenance_malformed_and_repeated_mismatch_keep_full_order(self):
        alternate = self.root / "alternate-invalid-provenance-malformed.html"
        alternate.write_bytes(self.artifact_bytes)
        malformed = {"type": "note", "msg": "{"}
        mismatch = self.note({"source": "reviewer",
                              "artifact": {
                                  "path": f"{self.relative_root}/alternate-invalid-provenance-malformed.html",
                                  "format": "html",
                                  "bytes_written": len(self.artifact_bytes)}})
        recovery = self.good()
        unknown = {"type": "status", "source": "reviewer",
                   "artifact": {"path": "../outside.html"},
                   "msg": "{ignored"}
        history = [malformed, mismatch, unknown, malformed, recovery,
                   unknown, mismatch, recovery]
        before = deepcopy(history)
        base = ["invalid provenance", "note is not JSON",
                "note is not JSON", "source mismatch"]
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                iter(history), self.ARTIFACT, provenance="  "),
                {"passed": False, "reasons": base})
        self.assertEqual(history, before)
        self.assertIs(history[0], history[3])
        self.assertIs(history[1], history[6])
        self.assertIs(history[4], history[7])

        failed = history + [mismatch, unknown]
        failed_before = deepcopy(failed)
        self.assertEqual(verify_delivery_audit(
            iter(failed), self.ARTIFACT, provenance="  "),
            {"passed": False,
             "reasons": base + ["artifact mismatch"]})
        self.assertEqual(failed, failed_before)

        def interrupted():
            yield from failed
            raise OSError("blackboard stream interrupted")

        self.assertEqual(verify_delivery_audit(
            interrupted(), self.ARTIFACT, provenance="  "),
            {"passed": False,
             "reasons": ["invalid provenance",
                          "note is not JSON",
                          "note is not JSON",
                          "invalid events",
                          "source mismatch",
                          "artifact mismatch"]})
        recovered = failed + [recovery, unknown]
        recovered_before = deepcopy(recovered)
        self.assertEqual(verify_delivery_audit(
            iter(recovered), self.ARTIFACT, provenance="  "),
            {"passed": False, "reasons": base})
        self.assertEqual(recovered, recovered_before)

    def test_invalid_provenance_empty_missing_note_and_recovery_converge(self):
        for events in ([], [{"type": "status"}]):
            before = deepcopy(events)
            with self.subTest(events=events):
                expected = {"passed": False,
                            "reasons": ["invalid provenance",
                                         "missing delivery note"]}
                for _ in range(2):
                    self.assertEqual(verify_delivery_audit(
                        iter(events), self.ARTIFACT, provenance="  "),
                        expected)
                self.assertEqual(events, before)

        def interrupted_empty():
            if False:
                yield None
            raise OSError("blackboard stream interrupted")

        self.assertEqual(verify_delivery_audit(
            interrupted_empty(), self.ARTIFACT, provenance="  "),
            {"passed": False,
             "reasons": ["invalid provenance",
                          "invalid events",
                          "missing delivery note"]})
        self.assertEqual(verify_delivery_audit(
            None, self.ARTIFACT, provenance="  "),
            {"passed": False,
             "reasons": ["invalid provenance",
                          "invalid events"]})

        recovery = [self.good()]
        recovery_before = deepcopy(recovery)
        self.assertEqual(verify_delivery_audit(
            iter(recovery), self.ARTIFACT, provenance="  "),
            {"passed": False,
             "reasons": ["invalid provenance",
                          "source mismatch"]})
        self.assertEqual(recovery, recovery_before)
        self.assertEqual(self.check([self.good()]), {"passed": True,
                                                      "reasons": []})

    def test_invalid_provenance_and_artifact_empty_events_precede_recovery_mismatch(self):
        invalid_artifact = dict(self.ARTIFACT, bytes_written=-1)
        for events in ([], [{"type": "status"}]):
            before = deepcopy(events)
            with self.subTest(events=events):
                expected = {"passed": False,
                            "reasons": ["invalid provenance",
                                         "invalid artifact",
                                         "missing delivery note"]}
                for _ in range(2):
                    self.assertEqual(verify_delivery_audit(
                        iter(events), invalid_artifact, provenance="  "),
                        expected)
                self.assertEqual(events, before)

        def interrupted_empty():
            if False:
                yield None
            raise OSError("blackboard stream interrupted")

        self.assertEqual(verify_delivery_audit(
            interrupted_empty(), invalid_artifact, provenance="  "),
            {"passed": False,
             "reasons": ["invalid provenance",
                          "invalid artifact",
                          "invalid events",
                          "missing delivery note"]})
        self.assertEqual(verify_delivery_audit(
            None, invalid_artifact, provenance="  "),
            {"passed": False,
             "reasons": ["invalid provenance",
                          "invalid artifact",
                          "invalid events"]})

        recovery = [self.good()]
        recovery_before = deepcopy((recovery, invalid_artifact))
        self.assertEqual(verify_delivery_audit(
            iter(recovery), invalid_artifact, provenance="  "),
            {"passed": False,
             "reasons": ["invalid provenance",
                          "invalid artifact",
                          "source mismatch",
                          "artifact mismatch"]})
        self.assertEqual((recovery, invalid_artifact), recovery_before)
        self.assertEqual(self.check([self.good()]), {"passed": True,
                                                      "reasons": []})

    def test_invalid_provenance_artifact_malformed_history_keeps_latest_note(self):
        invalid_artifact = dict(self.ARTIFACT, bytes_written=-1)
        malformed = {"type": "note", "msg": "{"}
        unknown = {"type": "status", "source": "reviewer",
                   "artifact": {"path": "../outside.html"},
                   "msg": "{ignored"}
        history = [malformed, self.good(), unknown, malformed, self.good(), unknown]
        before = deepcopy((history, invalid_artifact))
        expected = {"passed": False,
                    "reasons": ["invalid provenance",
                                 "invalid artifact",
                                 "note is not JSON",
                                 "note is not JSON",
                                 "source mismatch",
                                 "artifact mismatch"]}
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                iter(history), invalid_artifact, provenance="  "), expected)
        self.assertEqual((history, invalid_artifact), before)

        def interrupted():
            yield from history
            raise OSError("blackboard stream interrupted")

        self.assertEqual(verify_delivery_audit(
            interrupted(), invalid_artifact, provenance="  "),
            {"passed": False,
             "reasons": ["invalid provenance",
                          "invalid artifact",
                          "note is not JSON",
                          "note is not JSON",
                          "invalid events",
                          "source mismatch",
                          "artifact mismatch"]})
        recovered = history + [self.good()]
        recovered_before = deepcopy((recovered, invalid_artifact))
        self.assertEqual(verify_delivery_audit(
            iter(recovered), invalid_artifact, provenance="  "),
            {"passed": False,
             "reasons": ["invalid provenance",
                          "invalid artifact",
                          "note is not JSON",
                          "note is not JSON",
                          "source mismatch",
                          "artifact mismatch"]})
        self.assertEqual((recovered, invalid_artifact), recovered_before)

    def test_invalid_inputs_count_mixed_malformed_payload_types(self):
        invalid_artifact = dict(self.ARTIFACT, bytes_written=-1)
        malformed_json = {"type": "note", "msg": "{"}
        nonobject = self.note([])
        unknown = {"type": "status", "source": "reviewer",
                   "artifact": {"path": "../outside.html"},
                   "msg": "{ignored"}
        history = [malformed_json, nonobject, unknown, self.good(),
                   malformed_json, nonobject, unknown]
        before = deepcopy((history, invalid_artifact))
        parse_reasons = ["note is not JSON",
                         "note payload must be an object",
                         "note is not JSON",
                         "note payload must be an object"]
        expected = {"passed": False,
                    "reasons": ["invalid provenance",
                                 "invalid artifact"] + parse_reasons +
                    ["source mismatch", "artifact mismatch"]}
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                iter(history), invalid_artifact, provenance="  "), expected)
        self.assertEqual((history, invalid_artifact), before)

        def interrupted():
            yield from history
            raise OSError("blackboard stream interrupted")

        self.assertEqual(verify_delivery_audit(
            interrupted(), invalid_artifact, provenance="  "),
            {"passed": False,
             "reasons": ["invalid provenance",
                          "invalid artifact"] + parse_reasons +
                         ["invalid events",
                          "source mismatch",
                          "artifact mismatch"]})
        recovered = history + [self.good()]
        recovered_before = deepcopy((recovered, invalid_artifact))
        self.assertEqual(verify_delivery_audit(
            iter(recovered), invalid_artifact, provenance="  "), expected)
        self.assertEqual((recovered, invalid_artifact), recovered_before)

    def test_mixed_malformed_payload_references_preserve_identity_and_state(self):
        invalid_artifact = dict(self.ARTIFACT, bytes_written=-1)
        malformed_json = {"type": "note", "msg": "{"}
        nonobject = self.note([])
        unknown = {"type": "status", "source": "reviewer",
                   "artifact": {"path": "../outside.html"},
                   "msg": "{ignored"}
        history = [malformed_json, nonobject, unknown, self.good(),
                   malformed_json, nonobject, unknown]
        before = deepcopy((history, invalid_artifact))
        expected = {"passed": False,
                    "reasons": ["invalid provenance",
                                 "invalid artifact",
                                 "note is not JSON",
                                 "note payload must be an object",
                                 "note is not JSON",
                                 "note payload must be an object",
                                 "source mismatch",
                                 "artifact mismatch"]}
        self.assertEqual(verify_delivery_audit(
            iter(history), invalid_artifact, provenance="  "), expected)
        self.assertEqual((history, invalid_artifact), before)
        self.assertIs(history[0], history[4])
        self.assertIs(history[1], history[5])
        self.assertIs(history[2], history[6])

        recovered = history + [self.good()]
        recovered_before = deepcopy((recovered, invalid_artifact))
        self.assertEqual(verify_delivery_audit(
            iter(recovered), invalid_artifact, provenance="  "), expected)
        self.assertEqual((recovered, invalid_artifact), recovered_before)
        self.assertIs(recovered[0], recovered[4])
        self.assertEqual(self.check([self.good()]), {"passed": True,
                                                      "reasons": []})

    def test_mixed_malformed_references_interrupt_in_stable_order(self):
        invalid_artifact = dict(self.ARTIFACT, bytes_written=-1)
        malformed_json = {"type": "note", "msg": "{"}
        nonobject = self.note([])
        unknown = {"type": "status", "source": "reviewer",
                   "artifact": {"path": "../outside.html"},
                   "msg": "{ignored"}
        history = [malformed_json, nonobject, unknown, self.good(),
                   malformed_json, nonobject, unknown]
        before = deepcopy((history, invalid_artifact))
        expected = {"passed": False,
                    "reasons": ["invalid provenance",
                                 "invalid artifact",
                                 "note is not JSON",
                                 "note payload must be an object",
                                 "note is not JSON",
                                 "note payload must be an object",
                                 "invalid events",
                                 "source mismatch",
                                 "artifact mismatch"]}

        def interrupted():
            yield from history
            raise OSError("blackboard stream interrupted")

        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                interrupted(), invalid_artifact, provenance="  "), expected)
        self.assertEqual((history, invalid_artifact), before)
        self.assertIs(history[0], history[4])
        self.assertIs(history[1], history[5])
        self.assertIs(history[2], history[6])
        self.assertEqual(self.check([self.good()]), {"passed": True,
                                                      "reasons": []})

    def test_recovery_after_interruption_preserves_malformed_history_only(self):
        invalid_artifact = dict(self.ARTIFACT, bytes_written=-1)
        malformed_json = {"type": "note", "msg": "{"}
        nonobject = self.note([])
        unknown = {"type": "status", "source": "reviewer",
                   "artifact": {"path": "../outside.html"},
                   "msg": "{ignored"}
        history = [malformed_json, nonobject, unknown, self.good(),
                   malformed_json, nonobject, unknown]
        before = deepcopy((history, invalid_artifact))

        def interrupted():
            yield from history
            raise OSError("blackboard stream interrupted")

        interrupted_result = verify_delivery_audit(
            interrupted(), invalid_artifact, provenance="  " )
        self.assertEqual(interrupted_result, {"passed": False,
                                              "reasons": ["invalid provenance",
                                                           "invalid artifact",
                                                           "note is not JSON",
                                                           "note payload must be an object",
                                                           "note is not JSON",
                                                           "note payload must be an object",
                                                           "invalid events",
                                                           "source mismatch",
                                                           "artifact mismatch"]})
        self.assertEqual((history, invalid_artifact), before)

        recovered = history + [self.good()]
        recovered_before = deepcopy((recovered, invalid_artifact))
        self.assertEqual(verify_delivery_audit(
            iter(recovered), invalid_artifact, provenance="  "),
            {"passed": False,
             "reasons": ["invalid provenance",
                          "invalid artifact",
                          "note is not JSON",
                          "note payload must be an object",
                          "note is not JSON",
                          "note payload must be an object",
                          "source mismatch",
                          "artifact mismatch"]})
        self.assertEqual((recovered, invalid_artifact), recovered_before)
        self.assertEqual(self.check([self.good()]), {"passed": True,
                                                      "reasons": []})

    def test_multiple_recoveries_after_interrupt_ignore_unknown_tail(self):
        invalid_artifact = dict(self.ARTIFACT, bytes_written=-1)
        malformed_json = {"type": "note", "msg": "{"}
        nonobject = self.note([])
        unknown = {"type": "status", "source": "reviewer",
                   "artifact": {"path": "../outside.html"},
                   "msg": "{ignored"}
        recovery = self.good()
        history = [malformed_json, nonobject, unknown, recovery,
                   malformed_json, nonobject, unknown]
        recovered = history + [recovery, unknown, recovery, unknown]
        before = deepcopy((recovered, invalid_artifact))
        expected = {"passed": False,
                    "reasons": ["invalid provenance",
                                 "invalid artifact",
                                 "note is not JSON",
                                 "note payload must be an object",
                                 "note is not JSON",
                                 "note payload must be an object",
                                 "source mismatch",
                                 "artifact mismatch"]}
        for _ in range(2):
            self.assertEqual(verify_delivery_audit(
                iter(recovered), invalid_artifact, provenance="  "), expected)
        self.assertEqual((recovered, invalid_artifact), before)
        self.assertIs(recovered[0], recovered[4])
        self.assertIs(recovered[3], recovered[7])
        self.assertIs(recovered[7], recovered[9])
        self.assertEqual(self.check([self.good(), unknown]), {"passed": True,
                                                               "reasons": []})

    def test_mutated_recovery_then_replacement_note_is_isolated_after_interrupt(self):
        malformed = {"type": "note", "msg": "{"}
        recovery = self.good()
        history = [malformed, recovery]
        before = deepcopy(history)

        def interrupted():
            yield from history
            raise OSError("blackboard stream interrupted")

        self.assertEqual(self.check(interrupted()), {"passed": False,
                                                      "reasons": ["note is not JSON",
                                                                   "invalid events"]})
        self.assertEqual(history, before)

        recovery["msg"] = json.dumps({"source": "reviewer",
                                        "artifact": dict(self.ARTIFACT)})
        mutated_before = deepcopy(history)
        self.assertEqual(self.check(iter(history)), {"passed": False,
                                                      "reasons": ["note is not JSON",
                                                                   "source mismatch"]})
        self.assertEqual(history, mutated_before)

        replacement = self.good()
        replaced = history + [replacement]
        replaced_before = deepcopy(replaced)
        self.assertEqual(self.check(iter(replaced)), {"passed": False,
                                                       "reasons": ["note is not JSON"]})
        self.assertEqual(replaced, replaced_before)
        self.assertIs(replaced[1], recovery)
        self.assertIsNot(replaced[-1], recovery)
        self.assertEqual(self.check([self.good()]), {"passed": True,
                                                     "reasons": []})

    def test_in_place_recovery_append_mutation_and_removal_recompute_state(self):
        malformed = {"type": "note", "msg": "{"}
        history = [malformed]
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["note is not JSON",
                                                             "missing delivery note"]})

        recovery = self.good()
        history.append(recovery)
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["note is not JSON"]})

        recovery["msg"] = json.dumps({"source": "reviewer",
                                         "artifact": dict(self.ARTIFACT)})
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["note is not JSON",
                                                             "source mismatch"]})

        history.pop()
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["note is not JSON",
                                                             "missing delivery note"]})
        history.append(self.good())
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["note is not JSON"]})
        self.assertEqual(self.check([self.good()]), {"passed": True,
                                                     "reasons": []})

    def test_in_place_recovery_reordering_and_note_removal_recompute_reasons(self):
        malformed = {"type": "note", "msg": "{"}
        matching = self.good()
        mismatch = self.good()
        mismatch["msg"] = json.dumps({"source": "reviewer",
                                        "artifact": dict(self.ARTIFACT)})
        history = [malformed, matching, mismatch]

        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["note is not JSON",
                                                             "source mismatch"]})
        history[-2], history[-1] = history[-1], history[-2]
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["note is not JSON"]})

        history[:] = [malformed]
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["note is not JSON",
                                                             "missing delivery note"]})
        self.assertEqual(self.check([self.good()]), {"passed": True,
                                                     "reasons": []})

    def test_in_place_malformed_note_duplication_and_deletion_recount_reasons(self):
        malformed_json = {"type": "note", "msg": "{"}
        malformed_payload = self.note([])
        recovery = self.good()
        history = [malformed_json, malformed_payload, recovery]
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["note is not JSON",
                                                             "note payload must be an object"]})

        history.insert(1, malformed_json)
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["note is not JSON",
                                                             "note is not JSON",
                                                             "note payload must be an object"]})
        del history[1]
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["note is not JSON",
                                                             "note payload must be an object"]})
        del history[:2]
        self.assertEqual(self.check(history), {"passed": True,
                                                "reasons": []})
        history.clear()
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["missing delivery note"]})

    def test_in_place_malformed_event_replacement_and_payload_changes_recompute(self):
        event = {"type": "note", "msg": "{"}
        history = [event]
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["note is not JSON",
                                                             "missing delivery note"]})

        history[0] = {"type": "status", "msg": "ignored"}
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["missing delivery note"]})
        history[0] = event
        event["msg"] = json.dumps([])
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["note payload must be an object",
                                                             "missing delivery note"]})
        event["msg"] = json.dumps({"source": "reviewer",
                                      "artifact": dict(self.ARTIFACT)})
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["source mismatch"]})
        event["msg"] = json.dumps({"source": "auto",
                                      "artifact": dict(self.ARTIFACT)})
        self.assertEqual(self.check(history), {"passed": True, "reasons": []})

    def test_in_place_note_artifact_mutation_recomputes_mismatch_and_validation(self):
        event = self.good()
        history = [event]
        self.assertEqual(self.check(history), {"passed": True, "reasons": []})

        payload = json.loads(event["msg"])
        payload["artifact"]["path"] = "other.html"
        event["msg"] = json.dumps(payload)
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["invalid note artifact",
                                                             "artifact mismatch"]})

        payload["artifact"]["path"] = "../outside.html"
        event["msg"] = json.dumps(payload)
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["invalid note artifact",
                                                             "artifact mismatch"]})

        payload["artifact"] = dict(self.ARTIFACT)
        event["msg"] = json.dumps(payload)
        self.assertEqual(self.check(history), {"passed": True, "reasons": []})

    def test_in_place_note_source_and_artifact_types_recompute_reasons(self):
        event = self.good()
        history = [event]
        payload = json.loads(event["msg"])
        payload["source"] = None
        event["msg"] = json.dumps(payload)
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["invalid note source",
                                                             "source mismatch"]})

        payload["source"] = "reviewer"
        event["msg"] = json.dumps(payload)
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["source mismatch"]})

        payload["source"] = "auto"
        payload["artifact"]["bytes_written"] = True
        event["msg"] = json.dumps(payload)
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["invalid note artifact",
                                                             "artifact mismatch"]})
        payload["artifact"] = dict(self.ARTIFACT)
        event["msg"] = json.dumps(payload)
        self.assertEqual(self.check(history), {"passed": True, "reasons": []})

    def test_repeated_event_reference_mutation_is_visible_without_call_state_leak(self):
        event = self.good()
        history = [event, event]
        self.assertIs(history[0], history[1])
        self.assertEqual(self.check(history), {"passed": True, "reasons": []})

        payload = json.loads(event["msg"])
        payload["source"] = "reviewer"
        event["msg"] = json.dumps(payload)
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["source mismatch"]})
        payload["source"] = "auto"
        event["msg"] = json.dumps(payload)
        self.assertEqual(self.check(history), {"passed": True, "reasons": []})
        self.assertEqual(self.check([self.good()]), {"passed": True, "reasons": []})

    def test_repeated_event_reference_artifact_change_and_alias_removal_recompute(self):
        event = self.good()
        history = [event, event]
        other_path = self.root / "other.html"
        other_bytes = self.artifact_bytes
        other_path.write_bytes(other_bytes)
        payload = json.loads(event["msg"])
        payload["artifact"] = {"path": f"{self.relative_root}/other.html",
                                  "format": "html",
                                  "bytes_written": len(other_bytes)}
        event["msg"] = json.dumps(payload)
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["artifact mismatch"]})

        history.pop()
        self.assertIs(history[0], event)
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["artifact mismatch"]})
        history.clear()
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["missing delivery note"]})
        history.append(self.good())
        self.assertEqual(self.check(history), {"passed": True, "reasons": []})

    def test_in_place_history_and_note_mutation_recovery_order_recomputes(self):
        malformed = {"type": "note", "msg": "{"}
        history = [malformed]
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["note is not JSON",
                                                             "missing delivery note"]})

        recovery = self.good()
        history.append(recovery)
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["note is not JSON"]})
        malformed["type"] = "status"
        self.assertEqual(self.check(history), {"passed": True, "reasons": []})

        malformed["type"] = "note"
        malformed["msg"] = json.dumps([])
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["note payload must be an object"]})
        mismatch = self.good()
        mismatch["msg"] = json.dumps({"source": "reviewer",
                                        "artifact": dict(self.ARTIFACT)})
        history.append(mismatch)
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["note payload must be an object",
                                                             "source mismatch"]})
        history[-1] = self.good()
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["note payload must be an object"]})
        history.pop(0)
        self.assertEqual(self.check(history), {"passed": True, "reasons": []})

    def test_in_place_note_reordering_recomputes_latest_note_and_is_repeatable(self):
        malformed = {"type": "note", "msg": "{"}
        matching = self.good()
        mismatch = self.good()
        mismatch["msg"] = json.dumps({"source": "reviewer",
                                        "artifact": dict(self.ARTIFACT)})
        history = [malformed, matching, mismatch]
        mismatch_result = {"passed": False,
                           "reasons": ["note is not JSON", "source mismatch"]}
        self.assertEqual(self.check(history), mismatch_result)

        history[1], history[2] = history[2], history[1]
        matching_result = {"passed": False, "reasons": ["note is not JSON"]}
        for _ in range(2):
            self.assertEqual(self.check(history), matching_result)
        history[1], history[2] = history[2], history[1]
        self.assertEqual(self.check(history), mismatch_result)
        history.pop(0)
        self.assertEqual(self.check(history), {"passed": False,
                                                "reasons": ["source mismatch"]})

    def test_malformed_json_and_nonobject_values_are_rejected_without_crash(self):
        for bad in (None, [], True, 1, "text"):
            with self.subTest(bad=bad):
                result = self.check([self.good(), self.good(), self.note(bad)])
                self.assertFalse(result["passed"])
                self.assertIn("note payload must be an object", result["reasons"])
        for bad in (None, [], {"type": "note"}, {"type": "note", "msg": "{"}):
            with self.subTest(event=bad):
                self.assertFalse(self.check([self.good(), bad])["passed"])
        self.assertFalse(self.check(None)["passed"])

    def test_later_valid_note_does_not_erase_invalid_prior_note(self):
        for malformed, reason in (({"type": "note", "msg": "{"}, "note is not JSON"),
                                  (self.note([]), "note payload must be an object")):
            events = [self.good(), malformed, self.good()]
            before = deepcopy(events)
            with self.subTest(malformed=malformed):
                self.assertEqual(self.check(events), {"passed": False,
                                                      "reasons": [reason]})
                self.assertEqual(events, before)

    def test_null_missing_and_forged_fields_cannot_fall_back_to_old_note(self):
        invalid = [{"source": None, "artifact": None}, {"source": "auto"},
                   {"artifact": self.ARTIFACT}, {"source": "other", "artifact": self.ARTIFACT}]
        for changes in ({"path": ""}, {"path": "../report.html"},
                        {"format": "pdf"}, {"bytes_written": True},
                        {"bytes_written": -1}, {"bytes_written": "100"},
                        {"bytes_written": 101}):
            invalid.append({"source": "auto", "artifact": dict(self.ARTIFACT, **changes)})
        for payload in invalid:
            with self.subTest(payload=payload):
                self.assertFalse(self.check([self.good(), self.note(payload)])["passed"])

    def test_multiple_latest_note_errors_keep_history_and_do_not_fallback(self):
        invalid = self.note({"source": None, "artifact": {"path": ""}})
        malformed = {"type": "note", "msg": "{"}
        events = [self.good(), invalid, malformed, self.good()]
        before = deepcopy(events)
        self.assertEqual(self.check(iter(events)), {
            "passed": False,
            "reasons": ["invalid note source",
                         "invalid note artifact", "note is not JSON"]})
        self.assertEqual(events, before)

    def test_identically_invalid_artifact_is_not_consistent_success(self):
        for artifact in ({"path": "report.html"}, {}, {"path": "", "format": "html",
                                                       "bytes_written": 0}):
            with self.subTest(artifact=artifact):
                result = self.check([self.note({"source": "auto", "artifact": artifact})], artifact)
                self.assertFalse(result["passed"])
                self.assertIn("invalid artifact", result["reasons"])

    def test_artifact_must_exist_inside_project_with_matching_byte_count(self):
        for path, byte_count in ((self.ARTIFACT["path"], len(self.artifact_bytes) - 1),
                                 (f"{self.relative_root}/missing.html", len(self.artifact_bytes))):
            artifact = dict(self.ARTIFACT, path=path, bytes_written=byte_count)
            events = [self.note({"source": "auto", "artifact": artifact})]
            before = deepcopy((events, artifact))
            with self.subTest(path=path, byte_count=byte_count):
                result = self.check(events, artifact)
                self.assertFalse(result["passed"])
                self.assertIn("invalid artifact", result["reasons"])
                self.assertIn("invalid note artifact", result["reasons"])
                self.assertEqual((events, artifact), before)

    def test_invalid_file_paths_cannot_pass_by_matching_note_metadata(self):
        for path in ("report\0.html", ".", "./", r"..\outside.html",
                     r"C:\outside.html", "C:/outside.html", r"\\server\share\report.html"):
            artifact = dict(self.ARTIFACT, path=path)
            events = [self.note({"source": "auto", "artifact": artifact})]
            before = deepcopy((events, artifact))
            with self.subTest(path=path):
                result = self.check(events, artifact)
                self.assertFalse(result["passed"])
                self.assertIn("invalid artifact", result["reasons"])
                self.assertIn("invalid note artifact", result["reasons"])
                self.assertEqual((events, artifact), before)

    def test_relative_file_paths_with_spaces_and_unicode_remain_valid(self):
        for filename in ("墨斗 report.html", "report.html"):
            local = self.root / filename
            local.write_bytes(self.artifact_bytes)
            path = f"{self.relative_root}/{filename}"
            artifact = dict(self.ARTIFACT, path=path)
            result = self.check(
                [self.note({"source": "auto", "artifact": artifact})], artifact)
            self.assertEqual(result, {"passed": True, "reasons": []})

    def test_artifact_content_must_match_declared_format(self):
        malformed_files = (b"x" + self.artifact_bytes[1:],
                           self.artifact_bytes[:-7] + b"nothtml")
        for malformed in malformed_files:
            with self.subTest(malformed=malformed):
                self.artifact_path.write_bytes(malformed)
                note = self.note({"source": "auto", "artifact": self.ARTIFACT})
                result = self.check([note])
                self.assertFalse(result["passed"])
                self.assertIn("invalid artifact", result["reasons"])
                self.assertIn("invalid note artifact", result["reasons"])

        markdown = b"# Agent run report\n\n"
        local = self.root / "run.md"
        local.write_bytes(markdown)
        artifact = {"path": f"{self.relative_root}/run.md",
                    "format": "markdown", "bytes_written": len(markdown)}
        result = self.check([self.note({"source": "auto", "artifact": artifact})],
                            artifact)
        self.assertEqual(result, {"passed": True, "reasons": []})

    def test_invalid_format_markers_reject_before_fingerprinting(self):
        real_open = Path.open
        for format, prefix, suffix, offsets in (
                ("html", b"<!doctype html><html><body>", b"</body></html>", (0, -1)),
                ("markdown", b"# Agent run report\n\n", b"\n", (0,))):
            content = prefix + b"X" * 70000 + suffix
            for offset in offsets:
                with self.subTest(format=format, offset=offset):
                    malformed = bytearray(content)
                    malformed[offset] ^= 1
                    malformed = bytes(malformed)
                    self.artifact_path.write_bytes(malformed)
                    artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                    events = [self.note({"source": "auto", "artifact": artifact})]
                    before = deepcopy((events, artifact))
                    streams = []

                    def track_open(path, *args, **kwargs):
                        stream = real_open(path, *args, **kwargs)
                        streams.append(stream)
                        return stream

                    with patch.object(Path, "open", autospec=True, side_effect=track_open), patch(
                            "examples.verification_flow.hashlib.sha256",
                            side_effect=AssertionError("invalid markers must skip hashing")) as fingerprint:
                        self.assertEqual(self.check(iter(events), artifact), {
                            "passed": False,
                            "reasons": ["invalid artifact", "invalid note artifact"]})
                        fingerprint.assert_not_called()
                    self.assertEqual(len(streams), 2)
                    self.assertTrue(all(stream.closed for stream in streams))
                    self.assertEqual(self.artifact_path.read_bytes(), malformed)
                    self.assertEqual((events, artifact), before)
                    self.artifact_path.write_bytes(content)
                    self.assertEqual(self.check(iter(events), artifact),
                                     {"passed": True, "reasons": []})

    def test_empty_and_short_artifacts_are_rejected_without_poisoning_retry(self):
        for malformed in (b"", b"short", b"x" * 14):
            with self.subTest(size=len(malformed)):
                self.artifact_path.write_bytes(malformed)
                artifact = dict(self.ARTIFACT, bytes_written=len(malformed))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                self.assertEqual(self.check(events, artifact), {
                    "passed": False,
                    "reasons": ["invalid artifact", "invalid note artifact"]})
                self.assertEqual((events, artifact), before)
        self.artifact_path.write_bytes(self.artifact_bytes)
        self.assertEqual(self.check([self.good()]), {"passed": True, "reasons": []})

    def test_markdown_title_must_have_exported_line_boundary(self):
        content = b"# Agent run report\n\nSource: auto\n"
        local = self.root / "title.md"
        artifact = {"path": f"{self.relative_root}/title.md",
                    "format": "markdown", "bytes_written": len(content)}
        events = [self.note({"source": "auto", "artifact": artifact})]
        for malformed in (content.replace(b"report\n", b"reportX", 1),
                          content.replace(b"\n\n", b"\r\n", 1),
                          content.replace(b"\n\n", b"\nX", 1)):
            with self.subTest(content=malformed):
                self.assertEqual(len(malformed), len(content))
                local.write_bytes(malformed)
                self.assertEqual(self.check(events, artifact), {
                    "passed": False,
                    "reasons": ["invalid artifact", "invalid note artifact"]})
        local.write_bytes(content)
        self.assertEqual(self.check(events, artifact), {"passed": True, "reasons": []})

    def test_artifact_io_failures_reject_close_streams_and_allow_retry(self):
        real_open = Path.open
        events = [self.good()]
        before = deepcopy((events, self.ARTIFACT))
        for stage in ("open", "read", "seek"):
            streams = []

            def fail_io(path, *args, **kwargs):
                self.assertEqual(path, self.artifact_path)
                if stage == "open":
                    raise PermissionError("artifact open denied")
                stream = real_open(path, *args, **kwargs)
                streams.append(stream)
                proxy = MagicMock(wraps=stream)
                proxy.__enter__.return_value = proxy
                proxy.__exit__.side_effect = stream.__exit__
                getattr(proxy, stage).side_effect = OSError("artifact I/O failed")
                return proxy

            with self.subTest(stage=stage):
                with patch.object(Path, "open", autospec=True, side_effect=fail_io) as opener:
                    self.assertEqual(self.check(events), {
                        "passed": False,
                        "reasons": ["invalid artifact", "invalid note artifact"]})
                    self.assertEqual(opener.call_count, 2)
                self.assertEqual(len(streams), 0 if stage == "open" else 2)
                self.assertTrue(all(stream.closed for stream in streams))
                self.assertEqual((events, self.ARTIFACT), before)
                self.assertEqual(self.artifact_path.read_bytes(), self.artifact_bytes)
                self.assertEqual(self.check(events), {"passed": True, "reasons": []})

    def test_fingerprint_rewind_failure_rejects_and_allows_retry(self):
        real_open = Path.open
        for format, content in (("html", self.artifact_bytes),
                                ("markdown", b"# Agent run report\n\nSource: auto")):
            with self.subTest(format=format):
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                streams, seeks, injected = [], [], []

                def fail_fingerprint_rewind(path, *args, **kwargs):
                    self.assertEqual(path, self.artifact_path)
                    stream = real_open(path, *args, **kwargs)
                    streams.append(stream)
                    if len(streams) != 1:
                        return stream
                    proxy = MagicMock(wraps=stream)
                    proxy.__enter__.return_value = proxy
                    proxy.__exit__.side_effect = stream.__exit__

                    def seek(position, whence=os.SEEK_SET):
                        seeks.append((position, whence))
                        fingerprint_seek = (position, whence) == (0, os.SEEK_SET)
                        if fingerprint_seek:
                            injected.append(True)
                            raise OSError("fingerprint rewind failed")
                        return stream.seek(position, whence)

                    proxy.seek.side_effect = seek
                    return proxy

                with patch.object(Path, "open", autospec=True,
                                  side_effect=fail_fingerprint_rewind):
                    self.assertEqual(self.check(iter(events), artifact), {
                        "passed": False, "reasons": ["invalid artifact"]})
                self.assertTrue(injected)
                self.assertEqual(len(streams), 2)
                self.assertTrue(all(stream.closed for stream in streams))
                self.assertEqual(self.artifact_path.read_bytes(), content)
                self.assertEqual((events, artifact), before)
                self.assertEqual(self.check(iter(events), artifact),
                                 {"passed": True, "reasons": []})

    def test_fingerprint_constructor_failure_rejects_and_allows_retry(self):
        real_open, real_sha256 = Path.open, hashlib.sha256
        for format, content in (("html", self.artifact_bytes),
                                ("markdown", b"# Agent run report\n\nSource: auto")):
            for failing_call in (1, 2):
                with self.subTest(format=format, failing_call=failing_call):
                    self.artifact_path.write_bytes(content)
                    artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                    events = [self.note({"source": "auto", "artifact": artifact})]
                    before = deepcopy((events, artifact))
                    streams, opens, calls = [], 0, 0

                    def track_open(path, *args, **kwargs):
                        nonlocal opens
                        self.assertEqual(path, self.artifact_path)
                        opens += 1
                        stream = real_open(path, *args, **kwargs)
                        streams.append(stream)
                        return stream

                    def fail_constructor():
                        nonlocal calls
                        calls += 1
                        if calls == failing_call:
                            raise RuntimeError("SHA-256 unavailable")
                        return real_sha256()

                    with patch.object(Path, "open", autospec=True,
                                      side_effect=track_open), patch(
                            "examples.verification_flow.hashlib.sha256",
                            side_effect=fail_constructor):
                        self.assertEqual(self.check(iter(events), artifact), {
                            "passed": False, "reasons": ["invalid artifact"]})
                    self.assertEqual(calls, failing_call)
                    self.assertEqual(opens, 2 if failing_call == 1 else 3)
                    self.assertTrue(all(stream.closed for stream in streams))
                    self.assertEqual(self.artifact_path.read_bytes(), content)
                    self.assertEqual((events, artifact), before)
                    self.assertEqual(self.check(iter(events), artifact),
                                     {"passed": True, "reasons": []})

    def test_fingerprint_update_and_digest_failures_reject_and_retry(self):
        real_open, real_sha256 = Path.open, hashlib.sha256
        for format, content in (("html", self.artifact_bytes),
                                ("markdown", b"# Agent run report\n\nSource: auto")):
            for failing_call in (1, 2):
                for failure in ("update", "digest"):
                    with self.subTest(format=format, failing_call=failing_call,
                                      failure=failure):
                        self.artifact_path.write_bytes(content)
                        artifact = dict(self.ARTIFACT, format=format,
                                        bytes_written=len(content))
                        events = [self.note({"source": "auto", "artifact": artifact})]
                        before = deepcopy((events, artifact))
                        streams, opens, calls, injected = [], 0, 0, []

                        class BrokenHash:
                            def update(self, chunk):
                                if failure == "update":
                                    injected.append("update")
                                    raise RuntimeError("SHA-256 update failed")

                            def digest(self):
                                if failure == "digest":
                                    injected.append("digest")
                                    raise RuntimeError("SHA-256 digest failed")

                        def track_open(path, *args, **kwargs):
                            nonlocal opens
                            self.assertEqual(path, self.artifact_path)
                            opens += 1
                            stream = real_open(path, *args, **kwargs)
                            streams.append(stream)
                            return stream

                        def make_hash():
                            nonlocal calls
                            calls += 1
                            return BrokenHash() if calls == failing_call else real_sha256()

                        with patch.object(Path, "open", autospec=True,
                                          side_effect=track_open), patch(
                                "examples.verification_flow.hashlib.sha256",
                                side_effect=make_hash):
                            self.assertEqual(self.check(iter(events), artifact), {
                                "passed": False, "reasons": ["invalid artifact"]})
                        self.assertEqual(injected, [failure])
                        self.assertEqual(calls, failing_call)
                        self.assertEqual(opens, 2 if failing_call == 1 else 3)
                        self.assertTrue(all(stream.closed for stream in streams))
                        self.assertEqual(self.artifact_path.read_bytes(), content)
                        self.assertEqual((events, artifact), before)
                        self.assertEqual(self.check(iter(events), artifact),
                                         {"passed": True, "reasons": []})

    def test_fingerprint_requires_exact_bytes_from_binary_reads(self):
        real_open = Path.open
        class BytesSubclass(bytes):
            pass

        for format, content, digest_read in (
                ("html", self.artifact_bytes, 3),
                ("markdown", b"# Agent run report\n\nSource: auto", 2)):
            for failing_open in (1, 3):
                for result_type in ("bytearray", "memoryview", "bytes subclass", "text"):
                    with self.subTest(format=format, failing_open=failing_open,
                                      result_type=result_type):
                        self.artifact_path.write_bytes(content)
                        artifact = dict(self.ARTIFACT, format=format,
                                        bytes_written=len(content))
                        events = [self.note({"source": "auto", "artifact": artifact})]
                        before = deepcopy((events, artifact))
                        streams, opens, reads, injected = [], 0, 0, []

                        def inject_nonbytes(path, *args, **kwargs):
                            nonlocal opens
                            self.assertEqual(path, self.artifact_path)
                            opens += 1
                            stream = real_open(path, *args, **kwargs)
                            streams.append(stream)
                            if opens != failing_open:
                                return stream
                            proxy = MagicMock(wraps=stream)
                            proxy.__enter__.return_value = proxy
                            proxy.__exit__.side_effect = stream.__exit__

                            def read(size=-1):
                                nonlocal reads
                                reads += 1
                                data = stream.read(size)
                                if reads != digest_read:
                                    return data
                                injected.append(True)
                                if result_type == "bytearray":
                                    return bytearray(data)
                                if result_type == "memoryview":
                                    return memoryview(data)
                                if result_type == "bytes subclass":
                                    return BytesSubclass(data)
                                return data.decode("ascii")

                            proxy.read.side_effect = read
                            return proxy

                        with patch.object(Path, "open", autospec=True,
                                          side_effect=inject_nonbytes):
                            self.assertEqual(self.check(iter(events), artifact), {
                                "passed": False, "reasons": ["invalid artifact"]})
                        self.assertTrue(injected)
                        self.assertEqual(opens, 2 if failing_open == 1 else 3)
                        self.assertTrue(all(stream.closed for stream in streams))
                        self.assertEqual(self.artifact_path.read_bytes(), content)
                        self.assertEqual((events, artifact), before)
                        self.assertEqual(self.check(iter(events), artifact),
                                         {"passed": True, "reasons": []})

    def test_fingerprint_rejects_block_larger_than_requested(self):
        real_open = Path.open
        for format, content, digest_read in (
                ("html", self.artifact_bytes, 3),
                ("markdown", b"# Agent run report\n\nSource: auto", 2)):
            for failing_open in (1, 3):
                with self.subTest(format=format, failing_open=failing_open):
                    self.artifact_path.write_bytes(content)
                    artifact = dict(self.ARTIFACT, format=format,
                                    bytes_written=len(content))
                    events = [self.note({"source": "auto", "artifact": artifact})]
                    before = deepcopy((events, artifact))
                    streams, reads, probes, opens, injected = [], 0, [], 0, []

                    def overread(path, *args, **kwargs):
                        nonlocal reads, opens
                        self.assertEqual(path, self.artifact_path)
                        opens += 1
                        stream = real_open(path, *args, **kwargs)
                        streams.append(stream)
                        if opens != failing_open:
                            return stream
                        proxy = MagicMock(wraps=stream)
                        proxy.__enter__.return_value = proxy
                        proxy.__exit__.side_effect = stream.__exit__

                        def read(size=-1):
                            nonlocal reads
                            if size == 1:
                                probes.append(True)
                            reads += 1
                            data = stream.read(size)
                            if reads == digest_read:
                                injected.append(True)
                                return data + b"x"
                            return data

                        proxy.read.side_effect = read
                        return proxy

                    with patch.object(Path, "open", autospec=True, side_effect=overread):
                        self.assertEqual(self.check(iter(events), artifact), {
                            "passed": False, "reasons": ["invalid artifact"]})
                    self.assertTrue(injected)
                    self.assertFalse(probes)
                    self.assertEqual(opens, 2 if failing_open == 1 else 3)
                    self.assertTrue(all(stream.closed for stream in streams))
                    self.assertEqual(self.artifact_path.read_bytes(), content)
                    self.assertEqual((events, artifact), before)
                    self.assertEqual(self.check(iter(events), artifact),
                                     {"passed": True, "reasons": []})

    def test_fingerprint_rejects_overread_even_when_within_remaining(self):
        real_open = Path.open
        for format, prefix, suffix in (
                ("html", b"<!doctype html><html><body>", b"</body></html>"),
                ("markdown", b"# Agent run report\n\nBody: ", b"\n")):
            for failing_open in (1, 3):
                with self.subTest(format=format, failing_open=failing_open):
                    content = prefix + b"X" * (131073 - len(prefix) - len(suffix)) + suffix
                    self.artifact_path.write_bytes(content)
                    artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                    events = [self.note({"source": "auto", "artifact": artifact})]
                    before = deepcopy((events, artifact))
                    streams, digest_reads, opens, injected = [], [], 0, []

                    def overread(path, *args, **kwargs):
                        nonlocal opens
                        self.assertEqual(path, self.artifact_path)
                        opens += 1
                        stream = real_open(path, *args, **kwargs)
                        streams.append(stream)
                        if opens != failing_open:
                            return stream
                        proxy = MagicMock(wraps=stream)
                        proxy.__enter__.return_value = proxy
                        proxy.__exit__.side_effect = stream.__exit__

                        def read(size=-1):
                            if size > 32:
                                digest_reads.append(size)
                            data = stream.read(size)
                            if len(digest_reads) == 1:
                                injected.append(True)
                                return data + b"x"
                            return data

                        proxy.read.side_effect = read
                        return proxy

                    with patch.object(Path, "open", autospec=True, side_effect=overread):
                        self.assertEqual(self.check(iter(events), artifact), {
                            "passed": False, "reasons": ["invalid artifact"]})
                    self.assertTrue(injected)
                    self.assertEqual(digest_reads, [65536])
                    self.assertEqual(opens, 2 if failing_open == 1 else 3)
                    self.assertTrue(all(stream.closed for stream in streams))
                    self.assertEqual(self.artifact_path.read_bytes(), content)
                    self.assertEqual((events, artifact), before)
                    self.assertEqual(self.check(iter(events), artifact),
                                     {"passed": True, "reasons": []})

    def test_html_suffix_marker_read_failure_rejects_and_allows_retry(self):
        real_open = Path.open
        events = [self.good()]
        before = deepcopy((events, self.ARTIFACT))
        streams, reads, injected = [], 0, []

        def fail_suffix_read(path, *args, **kwargs):
            nonlocal reads
            self.assertEqual(path, self.artifact_path)
            stream = real_open(path, *args, **kwargs)
            streams.append(stream)
            if len(streams) != 1:
                return stream
            proxy = MagicMock(wraps=stream)
            proxy.__enter__.return_value = proxy
            proxy.__exit__.side_effect = stream.__exit__

            def read(size=-1):
                nonlocal reads
                reads += 1
                if reads == 2:
                    injected.append(True)
                    raise OSError("HTML suffix marker read failed")
                return stream.read(size)

            proxy.read.side_effect = read
            return proxy

        with patch.object(Path, "open", autospec=True, side_effect=fail_suffix_read):
            self.assertEqual(self.check(iter(events)), {
                "passed": False, "reasons": ["invalid artifact"]})
        self.assertTrue(injected)
        self.assertEqual(reads, 2)
        self.assertEqual(len(streams), 2)
        self.assertTrue(all(stream.closed for stream in streams))
        self.assertEqual(self.artifact_path.read_bytes(), self.artifact_bytes)
        self.assertEqual((events, self.ARTIFACT), before)
        self.assertEqual(self.check(iter(events)), {"passed": True, "reasons": []})

    def test_short_format_marker_reads_use_only_required_bytes(self):
        real_open = Path.open
        cases = (
            ("html", self.artifact_bytes, b"<!doctype html>", "prefix", True),
            ("markdown", b"# Agent run report\n\nSource: auto",
             b"# Agent run report\n\n", "prefix", True),
            ("html", self.artifact_bytes, b"</body></html>", "suffix", False),
        )
        for format, content, marker, stage, expected in cases:
            with self.subTest(format=format, stage=stage):
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                streams, returned = [], []

                def short_marker(path, *args, **kwargs):
                    stream = real_open(path, *args, **kwargs)
                    streams.append(stream)
                    if len(streams) != 1:
                        return stream
                    proxy = MagicMock(wraps=stream)
                    proxy.__enter__.return_value = proxy
                    proxy.__exit__.side_effect = stream.__exit__
                    first_prefix = [True]

                    def read(size=-1):
                        if stage == "prefix" and size == 32 and first_prefix[0]:
                            first_prefix[0] = False
                            data = stream.read(len(marker))
                            returned.append(data)
                            return data
                        if stage == "suffix" and size == 14:
                            data = stream.read(size - 1)
                            returned.append(data)
                            return data
                        return stream.read(size)

                    proxy.read.side_effect = read
                    return proxy

                with patch.object(Path, "open", autospec=True, side_effect=short_marker):
                    result = self.check(iter(events), artifact)
                if expected:
                    self.assertEqual(result, {"passed": True, "reasons": []})
                    self.assertEqual(len(streams), 3)
                else:
                    self.assertEqual(result, {
                        "passed": False, "reasons": ["invalid artifact"]})
                    self.assertEqual(len(streams), 2)
                expected_marker = marker if stage == "prefix" else marker[:-1]
                self.assertEqual(returned, [expected_marker])
                self.assertTrue(all(stream.closed for stream in streams))
                self.assertEqual(self.artifact_path.read_bytes(), content)
                self.assertEqual((events, artifact), before)
                self.assertEqual(self.check(iter(events), artifact),
                                 {"passed": True, "reasons": []})

    def test_html_artifact_change_after_suffix_read_fails_state_check(self):
        real_open = Path.open
        content = b"<!doctype html><html><body>OK</body></html>"
        self.artifact_path.write_bytes(content)
        artifact = dict(self.ARTIFACT, bytes_written=len(content))
        events = [self.note({"source": "auto", "artifact": artifact})]
        before = deepcopy((events, artifact))
        initial_stat = self.artifact_path.stat()
        offset = content.index(b"OK")
        streams, reads, mutated = [], 0, []

        def mutate_after_suffix(path, *args, **kwargs):
            nonlocal reads
            stream = real_open(path, *args, **kwargs)
            streams.append(stream)
            if len(streams) != 1:
                return stream
            proxy = MagicMock(wraps=stream)
            proxy.__enter__.return_value = proxy
            proxy.__exit__.side_effect = stream.__exit__

            def read(size=-1):
                nonlocal reads
                reads += 1
                data = stream.read(size)
                if reads == 2:
                    self.assertEqual(data, b"</body></html>")
                    with real_open(path, "r+b") as writer:
                        writer.seek(offset)
                        writer.write(b"NO")
                    os.utime(path, ns=(initial_stat.st_atime_ns,
                                      initial_stat.st_mtime_ns + 1_000_000_000))
                    mutated.append(True)
                return data

            proxy.read.side_effect = read
            return proxy

        with patch.object(Path, "open", autospec=True, side_effect=mutate_after_suffix):
            self.assertEqual(self.check(iter(events), artifact), {
                "passed": False, "reasons": ["invalid artifact"]})
        self.assertTrue(mutated)
        self.assertEqual(reads, 2)
        self.assertEqual(len(streams), 2)
        self.assertTrue(all(stream.closed for stream in streams))
        self.assertEqual(self.artifact_path.read_bytes(),
                         content[:offset] + b"NO" + content[offset + 2:])
        self.assertEqual((events, artifact), before)
        self.artifact_path.write_bytes(content)
        os.utime(self.artifact_path,
                 ns=(initial_stat.st_atime_ns, initial_stat.st_mtime_ns))
        self.assertEqual(self.check(iter(events), artifact),
                         {"passed": True, "reasons": []})

    def test_directory_suffix_cannot_be_hidden_by_path_normalization(self):
        for path in ("reports/", "reports//", "reports/.", "reports/run.html/",
                     "reports/run.html/."):
            with self.subTest(path=path):
                artifact = dict(self.ARTIFACT, path=path)
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                result = self.check(events, artifact)
                self.assertFalse(result["passed"])
                self.assertIn("invalid artifact", result["reasons"])
                self.assertIn("invalid note artifact", result["reasons"])
                self.assertEqual((events, artifact), before)
        for path in (f"{self.relative_root}/reports/run.html",
                     f"{self.relative_root}/reports/.report.html"):
            artifact = dict(self.ARTIFACT, path=path)
            local = Path.cwd() / path
            local.parent.mkdir(parents=True, exist_ok=True)
            local.write_bytes(self.artifact_bytes)
            self.assertTrue(self.check([
                self.note({"source": "auto", "artifact": artifact})], artifact)["passed"])

    def test_size_change_between_stat_and_open_rejects_and_allows_retry(self):
        real_open = Path.open
        for format, content in (("html", self.artifact_bytes),
                                ("markdown", b"# Agent run report\n\nSource: auto")):
            with self.subTest(format=format):
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                streams = []
                changed = content.replace(b"<body>", b"<body>extra", 1) if format == "html" else content + b"extra"

                def grow_before_open(path, *args, **kwargs):
                    self.assertEqual(path, self.artifact_path)
                    with real_open(path, "wb") as writer:
                        writer.write(changed)
                    stream = real_open(path, *args, **kwargs)
                    streams.append(stream)
                    return stream

                with patch.object(Path, "open", autospec=True, side_effect=grow_before_open):
                    self.assertEqual(self.check(events, artifact), {
                        "passed": False,
                        "reasons": ["invalid artifact", "invalid note artifact"]})
                self.assertEqual(len(streams), 1)
                self.assertTrue(streams[0].closed)
                self.assertEqual((events, artifact), before)
                self.assertEqual(self.artifact_path.read_bytes(), changed)
                self.artifact_path.write_bytes(content)
                self.assertEqual(self.check(events, artifact), {"passed": True, "reasons": []})

    def test_size_change_during_marker_reads_rejects_and_closes_stream(self):
        real_open = Path.open
        for format, content in (("html", self.artifact_bytes),
                                ("markdown", b"# Agent run report\n\nSource: auto")):
            with self.subTest(format=format):
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                streams = []

                def grow_after_markers(path, *args, **kwargs):
                    stream = real_open(path, *args, **kwargs)
                    streams.append(stream)
                    proxy = MagicMock(wraps=stream)
                    proxy.__enter__.return_value = proxy
                    proxy.__exit__.side_effect = stream.__exit__
                    reads = 0

                    def read_then_grow(*read_args):
                        nonlocal reads
                        data = stream.read(*read_args)
                        reads += 1
                        if reads == (2 if format == "html" else 1):
                            with real_open(path, "ab") as writer:
                                writer.write(b"changed during audit")
                        return data

                    proxy.read.side_effect = read_then_grow
                    return proxy

                with patch.object(Path, "open", autospec=True, side_effect=grow_after_markers):
                    self.assertEqual(self.check(events, artifact), {
                        "passed": False,
                        "reasons": ["invalid artifact", "invalid note artifact"]})
                self.assertEqual(len(streams), 1)
                self.assertTrue(streams[0].closed)
                self.assertEqual((events, artifact), before)
                self.artifact_path.write_bytes(content)
                self.assertEqual(self.check(events, artifact), {"passed": True, "reasons": []})

    def test_post_read_fstat_failure_rejects_closes_and_allows_fresh_retry(self):
        real_open, real_fstat = Path.open, os.fstat
        for format, content in (("html", self.artifact_bytes),
                                ("markdown", b"# Agent run report\n\nSource: auto")):
            with self.subTest(format=format):
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                streams, reads = [], []
                stat_calls = 0

                def track_open(path, *args, **kwargs):
                    stream = real_open(path, *args, **kwargs)
                    streams.append(stream)
                    proxy = MagicMock(wraps=stream)
                    proxy.__enter__.return_value = proxy
                    proxy.__exit__.side_effect = stream.__exit__

                    def track_read(*read_args):
                        reads.append(stream.fileno())
                        return stream.read(*read_args)

                    proxy.read.side_effect = track_read
                    return proxy

                def fail_after_read(descriptor):
                    nonlocal stat_calls
                    stat_calls += 1
                    if stat_calls % 2 == 0:
                        self.assertIn(descriptor, reads)
                        raise OSError("post-read file state unavailable")
                    return real_fstat(descriptor)

                with patch.object(Path, "open", autospec=True, side_effect=track_open), patch(
                        "examples.verification_flow.os.fstat", side_effect=fail_after_read):
                    self.assertEqual(self.check(iter(events), artifact), {
                        "passed": False,
                        "reasons": ["invalid artifact", "invalid note artifact"]})
                self.assertEqual(stat_calls, 4)
                self.assertEqual(len(reads), 4 if format == "html" else 2)
                self.assertEqual(len(streams), 2)
                self.assertTrue(all(stream.closed for stream in streams))
                self.assertEqual(self.artifact_path.read_bytes(), content)
                self.assertEqual((events, artifact), before)
                self.assertEqual(self.check(iter(events), artifact),
                                 {"passed": True, "reasons": []})

    def test_artifact_close_failure_rejects_and_retry_opens_fresh_stream(self):
        real_open = Path.open
        for format, content in (("html", self.artifact_bytes),
                                ("markdown", b"# Agent run report\n\nSource: auto")):
            with self.subTest(format=format):
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                streams, opens = [], 0

                def fail_first_close(path, *args, **kwargs):
                    nonlocal opens
                    self.assertEqual(path, self.artifact_path)
                    opens += 1
                    stream = real_open(path, *args, **kwargs)
                    streams.append(stream)
                    proxy = MagicMock(wraps=stream)
                    proxy.__enter__.return_value = proxy
                    if opens <= 2:
                        def failing_exit(*exit_args):
                            stream.close()
                            raise OSError("artifact close failed")
                        proxy.__exit__.side_effect = failing_exit
                    else:
                        proxy.__exit__.side_effect = stream.__exit__
                    return proxy

                with patch.object(Path, "open", autospec=True, side_effect=fail_first_close):
                    self.assertEqual(self.check(iter(events), artifact), {
                        "passed": False,
                        "reasons": ["invalid artifact", "invalid note artifact"]})
                self.assertEqual(opens, 2)
                self.assertTrue(all(stream.closed for stream in streams))
                self.assertEqual((events, artifact), before)
                self.assertEqual(self.artifact_path.read_bytes(), content)
                self.assertEqual(self.check(iter(events), artifact),
                                 {"passed": True, "reasons": []})

    def test_artifact_changed_after_last_note_cannot_use_stale_validation(self):
        for format, content in (("html", self.artifact_bytes),
                                ("markdown", b"# Agent run report\n\nSource: auto")):
            for change in ("size", "marker"):
                with self.subTest(format=format, change=change):
                    self.artifact_path.write_bytes(content)
                    artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                    events = [self.note({"source": "auto", "artifact": artifact})]
                    before = deepcopy((events, artifact))
                    changed = content + b"extra" if change == "size" else b"X" + content[1:]

                    def changing_events():
                        yield from events
                        self.artifact_path.write_bytes(changed)

                    self.assertEqual(self.check(changing_events(), artifact), {
                        "passed": False, "reasons": ["invalid artifact"]})
                    self.assertEqual(self.artifact_path.read_bytes(), changed)
                    self.assertEqual((events, artifact), before)
                    self.artifact_path.write_bytes(content)
                    self.assertEqual(self.check(iter(events), artifact),
                                     {"passed": True, "reasons": []})

    def test_same_size_valid_marker_replacement_during_events_rejects_snapshot(self):
        for format, content in (
                ("html", b"<!doctype html><html><body>OK</body></html>"),
                ("markdown", b"# Agent run report\n\nBody: OK\n")):
            with self.subTest(format=format):
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                changed = content.replace(b"OK", b"NO")

                def changing_events():
                    yield from events
                    self.assertEqual(len(changed), len(content))
                    self.artifact_path.write_bytes(changed)

                self.assertEqual(self.check(changing_events(), artifact), {
                    "passed": False, "reasons": ["invalid artifact"]})
                self.assertEqual(self.artifact_path.read_bytes(), changed)
                self.assertEqual((events, artifact), before)
                self.artifact_path.write_bytes(content)
                self.assertEqual(self.check(iter(events), artifact),
                                 {"passed": True, "reasons": []})

    def test_same_size_mutation_during_marker_reads_rejects_artifact(self):
        real_open = Path.open
        for format, content, original, replacement in (
                ("html", b"<!doctype html><html><body>OK</body></html>", b"OK", b"NO"),
                ("markdown", b"# Agent run report\n\nBody: OK\n", b"OK", b"NO")):
            with self.subTest(format=format):
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                opened, mutation = [], [False]

                def mutate_after_prefix(path, *args, **kwargs):
                    stream = real_open(path, *args, **kwargs)
                    opened.append(stream)
                    proxy = MagicMock(wraps=stream)
                    proxy.__enter__.return_value = proxy
                    proxy.__exit__.side_effect = stream.__exit__

                    def read_then_mutate(*read_args):
                        data = stream.read(*read_args)
                        if not mutation[0]:
                            with real_open(path, "r+b") as writer:
                                raw = writer.read()
                                self.assertIn(original, raw)
                                writer.seek(raw.index(original))
                                writer.write(replacement)
                                writer.flush()
                            mutation[0] = True
                        return data

                    proxy.read.side_effect = read_then_mutate
                    return proxy

                with patch.object(Path, "open", autospec=True, side_effect=mutate_after_prefix):
                    result = self.check(events, artifact)
                self.assertEqual(result, {
                    "passed": False, "reasons": ["invalid artifact"]})
                self.assertTrue(mutation[0])
                self.assertTrue(all(stream.closed for stream in opened))
                self.assertEqual((events, artifact), before)
                self.artifact_path.write_bytes(content)
                self.assertEqual(self.check(iter(events), artifact),
                                 {"passed": True, "reasons": []})

    def test_fingerprint_rejects_mtime_change_before_marker_reads(self):
        real_open = Path.open
        for format, content in (
                ("html", b"<!doctype html><html><body>OK</body></html>"),
                ("markdown", b"# Agent run report\n\nBody: OK\n")):
            with self.subTest(format=format):
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                initial_stat = self.artifact_path.stat()
                offset = content.index(b"OK")
                streams, mutated = [], []

                def mutate_before_prefix(path, *args, **kwargs):
                    stream = real_open(path, *args, **kwargs)
                    streams.append(stream)
                    if len(streams) != 1:
                        return stream
                    proxy = MagicMock(wraps=stream)
                    proxy.__enter__.return_value = proxy
                    proxy.__exit__.side_effect = stream.__exit__
                    first_read = [True]

                    def read(size=-1):
                        if first_read[0]:
                            first_read[0] = False
                            with real_open(path, "r+b") as writer:
                                writer.seek(offset)
                                writer.write(b"NO")
                            os.utime(path, ns=(initial_stat.st_atime_ns,
                                              initial_stat.st_mtime_ns + 1_000_000_000))
                            mutated.append(True)
                        return stream.read(size)

                    proxy.read.side_effect = read
                    return proxy

                with patch.object(Path, "open", autospec=True,
                                  side_effect=mutate_before_prefix):
                    self.assertEqual(self.check(iter(events), artifact), {
                        "passed": False, "reasons": ["invalid artifact"]})
                self.assertTrue(mutated)
                self.assertEqual(len(streams), 2)
                self.assertTrue(all(stream.closed for stream in streams))
                self.assertEqual(self.artifact_path.read_bytes(),
                                 content[:offset] + b"NO" + content[offset + 2:])
                self.assertEqual((events, artifact), before)
                self.artifact_path.write_bytes(content)
                os.utime(self.artifact_path,
                         ns=(initial_stat.st_atime_ns, initial_stat.st_mtime_ns))
                self.assertEqual(self.check(iter(events), artifact),
                                 {"passed": True, "reasons": []})

    def test_same_size_rewrite_with_restored_mtime_during_events_is_rejected(self):
        for format, content, original, replacement in (
                ("html", b"<!doctype html><html><body>OK</body></html>", b"OK", b"NO"),
                ("markdown", b"# Agent run report\n\nBody: OK\n", b"OK", b"NO")):
            with self.subTest(format=format):
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                initial_stat = self.artifact_path.stat()
                changed = content.replace(original, replacement)

                def rewriting_events():
                    yield from events
                    self.artifact_path.write_bytes(changed)
                    os.utime(self.artifact_path,
                             ns=(initial_stat.st_atime_ns, initial_stat.st_mtime_ns))

                self.assertEqual(self.check(rewriting_events(), artifact), {
                    "passed": False, "reasons": ["invalid artifact"]})
                changed_stat = self.artifact_path.stat()
                self.assertEqual(self.artifact_path.read_bytes(), changed)
                self.assertEqual(changed_stat.st_ino, initial_stat.st_ino)
                self.assertEqual(changed_stat.st_size, initial_stat.st_size)
                self.assertEqual(changed_stat.st_mtime_ns, initial_stat.st_mtime_ns)
                self.assertEqual((events, artifact), before)
                self.artifact_path.write_bytes(content)
                os.utime(self.artifact_path,
                         ns=(initial_stat.st_atime_ns, initial_stat.st_mtime_ns))
                self.assertEqual(self.check(iter(events), artifact),
                                 {"passed": True, "reasons": []})

    def test_delivery_fingerprint_covers_all_chunks_of_large_artifact(self):
        for format, prefix, suffix in (
                ("html", b"<!doctype html><html><body>", b"</body></html>"),
                ("markdown", b"# Agent run report\n\nBody: ", b"\n")):
            with self.subTest(format=format):
                content = prefix + b"A" * 70000 + b"TAIL" + suffix
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                initial_stat = self.artifact_path.stat()
                changed = content.replace(b"TAIL", b"FAIL")

                def rewriting_events():
                    yield from events
                    self.artifact_path.write_bytes(changed)
                    os.utime(self.artifact_path,
                             ns=(initial_stat.st_atime_ns, initial_stat.st_mtime_ns))

                self.assertEqual(self.check(rewriting_events(), artifact), {
                    "passed": False, "reasons": ["invalid artifact"]})
                changed_stat = self.artifact_path.stat()
                self.assertEqual(changed_stat.st_size, len(content))
                self.assertEqual(changed_stat.st_mtime_ns, initial_stat.st_mtime_ns)
                self.assertEqual(self.artifact_path.read_bytes(), changed)
                self.assertEqual((events, artifact), before)
                self.artifact_path.write_bytes(content)
                os.utime(self.artifact_path,
                         ns=(initial_stat.st_atime_ns, initial_stat.st_mtime_ns))
                self.assertEqual(self.check(iter(events), artifact),
                                 {"passed": True, "reasons": []})

    def test_fingerprint_rejects_same_size_mutation_during_digest(self):
        real_open = Path.open
        for format, prefix, suffix in (
                ("html", b"<!doctype html><html><body>", b"</body></html>"),
                ("markdown", b"# Agent run report\n\nBody: ", b"\n")):
            with self.subTest(format=format):
                content = prefix + b"A" * 70000 + suffix
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                initial_stat = self.artifact_path.stat()
                offset = len(prefix) + 69000
                streams, reads, mutated = [], 0, []

                def mutate_during_hash(path, *args, **kwargs):
                    nonlocal reads
                    stream = real_open(path, *args, **kwargs)
                    streams.append(stream)
                    if len(streams) != 1:
                        return stream
                    proxy = MagicMock(wraps=stream)
                    proxy.__enter__.return_value = proxy
                    proxy.__exit__.side_effect = stream.__exit__

                    def read(size=-1):
                        nonlocal reads
                        reads += 1
                        data = stream.read(size)
                        if reads == (3 if format == "html" else 2):
                            with real_open(path, "r+b") as writer:
                                writer.seek(offset)
                                writer.write(b"Z")
                            os.utime(path, ns=(initial_stat.st_atime_ns,
                                              initial_stat.st_mtime_ns + 1_000_000_000))
                            mutated.append(True)
                        return data

                    proxy.read.side_effect = read
                    return proxy

                with patch.object(Path, "open", autospec=True,
                                  side_effect=mutate_during_hash):
                    self.assertEqual(self.check(iter(events), artifact), {
                        "passed": False, "reasons": ["invalid artifact"]})
                self.assertTrue(mutated)
                self.assertEqual(len(streams), 2)
                self.assertTrue(all(stream.closed for stream in streams))
                self.assertEqual(self.artifact_path.stat().st_size, len(content))
                self.assertEqual(self.artifact_path.read_bytes(),
                                 content[:offset] + b"Z" + content[offset + 1:])
                self.assertEqual((events, artifact), before)
                self.artifact_path.write_bytes(content)
                os.utime(self.artifact_path,
                         ns=(initial_stat.st_atime_ns, initial_stat.st_mtime_ns))
                self.assertEqual(self.check(iter(events), artifact),
                                 {"passed": True, "reasons": []})

    def test_fingerprint_snapshot_detects_rewrite_of_already_read_chunk(self):
        real_open = Path.open
        for format, prefix, suffix in (
                ("html", b"<!doctype html><html><body>", b"</body></html>"),
                ("markdown", b"# Agent run report\n\nBody: ", b"\n")):
            with self.subTest(format=format):
                content = prefix + b"A" * 70000 + suffix
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                initial_stat = self.artifact_path.stat()
                offset = 128
                streams, reads, mutated = [], 0, []

                def rewrite_hashed_chunk(path, *args, **kwargs):
                    nonlocal reads
                    stream = real_open(path, *args, **kwargs)
                    streams.append(stream)
                    if len(streams) != 1:
                        return stream
                    proxy = MagicMock(wraps=stream)
                    proxy.__enter__.return_value = proxy
                    proxy.__exit__.side_effect = stream.__exit__

                    def read(size=-1):
                        nonlocal reads
                        reads += 1
                        data = stream.read(size)
                        if reads == (3 if format == "html" else 2):
                            with real_open(path, "r+b") as writer:
                                writer.seek(offset)
                                writer.write(b"Z")
                            os.utime(path, ns=(initial_stat.st_atime_ns,
                                              initial_stat.st_mtime_ns))
                            mutated.append(True)
                        return data

                    proxy.read.side_effect = read
                    return proxy

                with patch.object(Path, "open", autospec=True,
                                  side_effect=rewrite_hashed_chunk):
                    self.assertEqual(self.check(iter(events), artifact), {
                        "passed": False, "reasons": ["invalid artifact"]})
                self.assertTrue(mutated)
                self.assertEqual(len(streams), 3)
                self.assertTrue(all(stream.closed for stream in streams))
                changed = content[:offset] + b"Z" + content[offset + 1:]
                self.assertEqual(self.artifact_path.read_bytes(), changed)
                changed_stat = self.artifact_path.stat()
                self.assertEqual(changed_stat.st_size, initial_stat.st_size)
                self.assertEqual(changed_stat.st_mtime_ns, initial_stat.st_mtime_ns)
                self.assertEqual((events, artifact), before)
                self.artifact_path.write_bytes(content)
                os.utime(self.artifact_path,
                         ns=(initial_stat.st_atime_ns, initial_stat.st_mtime_ns))
                self.assertEqual(self.check(iter(events), artifact),
                                 {"passed": True, "reasons": []})

    def test_fingerprint_rejects_change_between_markers_and_digest_scan(self):
        real_open = Path.open
        for format, content in (
                ("html", b"<!doctype html><html><body>OK</body></html>"),
                ("markdown", b"# Agent run report\n\nBody: OK\n")):
            with self.subTest(format=format):
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                initial_stat = self.artifact_path.stat()
                offset = content.index(b"OK")
                streams, mutated = [], []

                def mutate_at_digest_seek(path, *args, **kwargs):
                    stream = real_open(path, *args, **kwargs)
                    streams.append(stream)
                    if len(streams) != 1:
                        return stream
                    proxy = MagicMock(wraps=stream)
                    proxy.__enter__.return_value = proxy
                    proxy.__exit__.side_effect = stream.__exit__

                    def seek(position, whence=os.SEEK_SET):
                        if position == 0 and whence == os.SEEK_SET and not mutated:
                            with real_open(path, "r+b") as writer:
                                writer.seek(offset)
                                writer.write(b"NO")
                            os.utime(path, ns=(initial_stat.st_atime_ns,
                                              initial_stat.st_mtime_ns + 1_000_000_000))
                            mutated.append(True)
                        return stream.seek(position, whence)

                    proxy.seek.side_effect = seek
                    return proxy

                with patch.object(Path, "open", autospec=True,
                                  side_effect=mutate_at_digest_seek):
                    self.assertEqual(self.check(iter(events), artifact), {
                        "passed": False, "reasons": ["invalid artifact"]})
                self.assertTrue(mutated)
                self.assertEqual(len(streams), 2)
                self.assertTrue(all(stream.closed for stream in streams))
                self.assertEqual(self.artifact_path.read_bytes(),
                                 content[:offset] + b"NO" + content[offset + 2:])
                self.assertEqual((events, artifact), before)
                self.artifact_path.write_bytes(content)
                os.utime(self.artifact_path,
                         ns=(initial_stat.st_atime_ns, initial_stat.st_mtime_ns))
                self.assertEqual(self.check(iter(events), artifact),
                                 {"passed": True, "reasons": []})

    def test_fingerprint_accepts_chunk_boundary_artifact_sizes(self):
        for format, prefix, suffix in (
                ("html", b"<!doctype html><html><body>", b"</body></html>"),
                ("markdown", b"# Agent run report\n\nBody: ", b"\n")):
            for size in (65535, 65536, 65537, 131072):
                with self.subTest(format=format, size=size):
                    padding = b"X" * (size - len(prefix) - len(suffix))
                    content = prefix + padding + suffix
                    self.artifact_path.write_bytes(content)
                    artifact = dict(self.ARTIFACT, format=format, bytes_written=size)
                    events = [self.note({"source": "auto", "artifact": artifact})]
                    before = deepcopy((events, artifact))
                    self.assertEqual(self.check(iter(events), artifact), {
                        "passed": True, "reasons": []})
                    self.assertEqual(self.artifact_path.read_bytes(), content)
                    self.assertEqual((events, artifact), before)

    def test_fingerprint_stops_after_declared_size_and_detects_growth(self):
        real_open = Path.open
        for format, content, expected_reads in (
                ("html", self.artifact_bytes, 4),
                ("markdown", b"# Agent run report\n\nSource: auto", 3)):
            with self.subTest(format=format):
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                streams, digest_reads, mutated = [], [], [False]

                def grow_during_digest(path, *args, **kwargs):
                    self.assertEqual(path, self.artifact_path)
                    stream = real_open(path, *args, **kwargs)
                    streams.append(stream)
                    if len(streams) != 1:
                        return stream
                    proxy = MagicMock(wraps=stream)
                    proxy.__enter__.return_value = proxy
                    proxy.__exit__.side_effect = stream.__exit__

                    def read(size=-1):
                        digest_reads.append(size)
                        data = stream.read(size)
                        if len(digest_reads) == (3 if format == "html" else 2):
                            with real_open(path, "ab") as writer:
                                writer.write(b"growth")
                            mutated[0] = True
                        return data

                    proxy.read.side_effect = read
                    return proxy

                with patch.object(Path, "open", autospec=True,
                                  side_effect=grow_during_digest):
                    self.assertEqual(self.check(events, artifact), {
                        "passed": False,
                        "reasons": ["invalid artifact", "invalid note artifact"]})
                self.assertTrue(mutated[0])
                self.assertEqual(len(digest_reads), expected_reads)
                self.assertTrue(all(stream.closed for stream in streams))
                self.assertEqual(self.artifact_path.read_bytes(), content + b"growth")
                self.assertEqual((events, artifact), before)
                self.artifact_path.write_bytes(content)
                self.assertEqual(self.check(iter(events), artifact),
                                 {"passed": True, "reasons": []})

    def test_fingerprint_rejects_truncation_before_declared_size(self):
        real_open = Path.open
        for format, content, digest_read in (
                ("html", self.artifact_bytes, 3),
                ("markdown", b"# Agent run report\n\nSource: auto", 2)):
            with self.subTest(format=format):
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                streams, reads, truncated = [], 0, []

                def truncate_during_digest(path, *args, **kwargs):
                    nonlocal reads
                    self.assertEqual(path, self.artifact_path)
                    stream = real_open(path, *args, **kwargs)
                    streams.append(stream)
                    proxy = MagicMock(wraps=stream)
                    proxy.__enter__.return_value = proxy
                    proxy.__exit__.side_effect = stream.__exit__

                    def read(size=-1):
                        nonlocal reads
                        reads += 1
                        if reads == digest_read:
                            with real_open(path, "r+b") as writer:
                                writer.truncate(0)
                            truncated.append(True)
                        return stream.read(size)

                    proxy.read.side_effect = read
                    return proxy

                with patch.object(Path, "open", autospec=True,
                                  side_effect=truncate_during_digest):
                    self.assertEqual(self.check(events, artifact), {
                        "passed": False,
                        "reasons": ["invalid artifact", "invalid note artifact"]})
                self.assertTrue(truncated)
                self.assertEqual(len(streams), 1)
                self.assertTrue(streams[0].closed)
                self.assertEqual(self.artifact_path.read_bytes(), b"")
                self.assertEqual((events, artifact), before)
                self.artifact_path.write_bytes(content)
                self.assertEqual(self.check(iter(events), artifact),
                                 {"passed": True, "reasons": []})

    def test_fingerprint_retries_short_positive_reads_until_declared_size(self):
        real_open = Path.open
        for format, prefix, suffix in (
                ("html", b"<!doctype html><html><body>", b"</body></html>"),
                ("markdown", b"# Agent run report\n\nBody: ", b"\n")):
            with self.subTest(format=format):
                content = prefix + b"X" * 70000 + suffix
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                opens, streams, short_requests = 0, [], []

                def short_reads(path, *args, **kwargs):
                    nonlocal opens
                    self.assertEqual(path, self.artifact_path)
                    opens += 1
                    stream = real_open(path, *args, **kwargs)
                    streams.append(stream)
                    if opens == 2:
                        return stream
                    proxy = MagicMock(wraps=stream)
                    proxy.__enter__.return_value = proxy
                    proxy.__exit__.side_effect = stream.__exit__
                    read_calls = 0

                    def read(size=-1):
                        nonlocal read_calls
                        read_calls += 1
                        marker_reads = 2 if format == "html" else 1
                        if read_calls > marker_reads and size > 4093:
                            short_requests.append(size)
                            return stream.read(4093)
                        return stream.read(size)

                    proxy.read.side_effect = read
                    return proxy

                with patch.object(Path, "open", autospec=True, side_effect=short_reads):
                    self.assertEqual(self.check(iter(events), artifact), {
                        "passed": True, "reasons": []})
                self.assertGreater(len(short_requests), 1)
                expected_requests, remaining = [], len(content)
                while remaining:
                    requested = min(65536, remaining)
                    if requested > 4093:
                        expected_requests.append(requested)
                    remaining -= min(requested, 4093)
                self.assertEqual(short_requests, expected_requests * 2)
                self.assertEqual(opens, 3)
                self.assertTrue(all(stream.closed for stream in streams))
                self.assertEqual(self.artifact_path.read_bytes(), content)
                self.assertEqual((events, artifact), before)

    def test_fingerprint_short_read_then_eof_rejects_and_allows_retry(self):
        real_open = Path.open
        for format, prefix, suffix in (
                ("html", b"<!doctype html><html><body>", b"</body></html>"),
                ("markdown", b"# Agent run report\n\nBody: ", b"\n")):
            for failing_open in (1, 3):
                with self.subTest(format=format, failing_open=failing_open):
                    content = prefix + b"X" * 70000 + suffix
                    self.artifact_path.write_bytes(content)
                    artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                    events = [self.note({"source": "auto", "artifact": artifact})]
                    before = deepcopy((events, artifact))
                    streams, requests, returned, probes = [], [], [], []

                    def premature_eof(path, *args, **kwargs):
                        self.assertEqual(path, self.artifact_path)
                        stream = real_open(path, *args, **kwargs)
                        streams.append(stream)
                        if len(streams) != failing_open:
                            return stream
                        proxy = MagicMock(wraps=stream)
                        proxy.__enter__.return_value = proxy
                        proxy.__exit__.side_effect = stream.__exit__

                        def read(size=-1):
                            if size == 1:
                                probes.append(True)
                            if size <= 32:
                                return stream.read(size)
                            requests.append(size)
                            data = stream.read(4093) if len(requests) == 1 else b""
                            returned.append(len(data))
                            return data

                        proxy.read.side_effect = read
                        return proxy

                    with patch.object(Path, "open", autospec=True, side_effect=premature_eof):
                        self.assertEqual(self.check(iter(events), artifact), {
                            "passed": False, "reasons": ["invalid artifact"]})
                    self.assertEqual(returned, [4093, 0])
                    self.assertFalse(probes)
                    self.assertEqual(len(streams), 2 if failing_open == 1 else 3)
                    self.assertTrue(all(stream.closed for stream in streams))
                    self.assertEqual(self.artifact_path.read_bytes(), content)
                    self.assertEqual((events, artifact), before)
                    self.assertEqual(self.check(iter(events), artifact),
                                     {"passed": True, "reasons": []})

    def test_fingerprint_zero_progress_stops_without_eof_probe(self):
        real_open = Path.open
        for format, prefix, suffix, marker_reads in (
                ("html", b"<!doctype html><html><body>", b"</body></html>", 2),
                ("markdown", b"# Agent run report\n\nBody: ", b"\n", 1)):
            for failing_open in (1, 3):
                with self.subTest(format=format, failing_open=failing_open):
                    content = prefix + b"X" * 70000 + suffix
                    self.artifact_path.write_bytes(content)
                    artifact = dict(self.ARTIFACT, format=format,
                                    bytes_written=len(content))
                    events = [self.note({"source": "auto", "artifact": artifact})]
                    before = deepcopy((events, artifact))
                    streams, reads, probes, opens = [], 0, [], 0

                    def no_progress(path, *args, **kwargs):
                        nonlocal opens
                        self.assertEqual(path, self.artifact_path)
                        opens += 1
                        stream = real_open(path, *args, **kwargs)
                        streams.append(stream)
                        if opens != failing_open:
                            return stream
                        proxy = MagicMock(wraps=stream)
                        proxy.__enter__.return_value = proxy
                        proxy.__exit__.side_effect = stream.__exit__

                        def read(size=-1):
                            nonlocal reads
                            if size == 1:
                                probes.append(True)
                            reads += 1
                            if reads == marker_reads + 1:
                                return b""
                            return stream.read(size)

                        proxy.read.side_effect = read
                        return proxy

                    with patch.object(Path, "open", autospec=True, side_effect=no_progress):
                        self.assertEqual(self.check(iter(events), artifact), {
                            "passed": False, "reasons": ["invalid artifact"]})
                    self.assertEqual(reads, marker_reads + 1)
                    self.assertFalse(probes)
                    self.assertEqual(opens, 2 if failing_open == 1 else 3)
                    self.assertTrue(all(stream.closed for stream in streams))
                    self.assertEqual(self.artifact_path.read_bytes(), content)
                    self.assertEqual((events, artifact), before)
                    self.assertEqual(self.check(iter(events), artifact),
                                     {"passed": True, "reasons": []})

    def test_fingerprint_eof_probe_unavailable_rejects_and_allows_retry(self):
        real_open = Path.open
        class BytesSubclass(bytes):
            pass

        for format, content in (("html", self.artifact_bytes),
                                ("markdown", b"# Agent run report\n\nSource: auto")):
            for failing_open in (1, 3):
                for failure in ("error", "no data", "bytearray", "memoryview",
                                "bytes subclass", "unexpected data"):
                    with self.subTest(format=format, failing_open=failing_open, failure=failure):
                        self.artifact_path.write_bytes(content)
                        artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                        events = [self.note({"source": "auto", "artifact": artifact})]
                        before = deepcopy((events, artifact))
                        streams, probes = [], []

                        def unavailable_probe(path, *args, **kwargs):
                            self.assertEqual(path, self.artifact_path)
                            stream = real_open(path, *args, **kwargs)
                            streams.append(stream)
                            if len(streams) != failing_open:
                                return stream
                            proxy = MagicMock(wraps=stream)
                            proxy.__enter__.return_value = proxy
                            proxy.__exit__.side_effect = stream.__exit__

                            def read(size=-1):
                                if size != 1:
                                    return stream.read(size)
                                probes.append(stream.tell())
                                if failure == "error":
                                    raise OSError("artifact EOF probe unavailable")
                                return {"no data": None, "bytearray": bytearray(),
                                        "memoryview": memoryview(b""),
                                        "bytes subclass": BytesSubclass(b""),
                                        "unexpected data": b"x"}[failure]

                            proxy.read.side_effect = read
                            return proxy

                        with patch.object(Path, "open", autospec=True,
                                          side_effect=unavailable_probe):
                            self.assertEqual(self.check(iter(events), artifact), {
                                "passed": False, "reasons": ["invalid artifact"]})
                        self.assertEqual(probes, [len(content)])
                        self.assertEqual(len(streams), 2 if failing_open == 1 else 3)
                        self.assertTrue(all(stream.closed for stream in streams))
                        self.assertEqual(self.artifact_path.read_bytes(), content)
                        self.assertEqual((events, artifact), before)
                        self.assertEqual(self.check(iter(events), artifact),
                                         {"passed": True, "reasons": []})

    def test_fingerprint_read_failure_rejects_and_allows_complete_retry(self):
        real_open = Path.open
        for format, content, digest_read in (
                ("html", self.artifact_bytes, 3),
                ("markdown", b"# Agent run report\n\nSource: auto", 2)):
            with self.subTest(format=format):
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                streams, reads, opens, injected = [], 0, 0, []

                def fail_digest_read(path, *args, **kwargs):
                    nonlocal reads, opens
                    self.assertEqual(path, self.artifact_path)
                    opens += 1
                    stream = real_open(path, *args, **kwargs)
                    streams.append(stream)
                    if opens == 1:
                        proxy = MagicMock(wraps=stream)
                        proxy.__enter__.return_value = proxy
                        proxy.__exit__.side_effect = stream.__exit__

                        def read(*read_args):
                            nonlocal reads
                            reads += 1
                            if reads == digest_read:
                                injected.append(True)
                                raise OSError("artifact fingerprint read failed")
                            return stream.read(*read_args)

                        proxy.read.side_effect = read
                        return proxy
                    return stream

                with patch.object(Path, "open", autospec=True,
                                  side_effect=fail_digest_read):
                    self.assertEqual(self.check(events, artifact), {
                        "passed": False, "reasons": ["invalid artifact"]})
                self.assertTrue(injected)
                self.assertEqual(opens, 2)
                self.assertTrue(all(stream.closed for stream in streams))
                self.assertEqual(self.artifact_path.read_bytes(), content)
                self.assertEqual((events, artifact), before)
                self.assertEqual(self.check(iter(events), artifact),
                                 {"passed": True, "reasons": []})

    def test_terminal_fingerprint_read_failure_rejects_and_allows_retry(self):
        real_open = Path.open
        for format, content, digest_read in (
                ("html", self.artifact_bytes, 3),
                ("markdown", b"# Agent run report\n\nSource: auto", 2)):
            with self.subTest(format=format):
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                streams, reads, opens, injected = [], 0, 0, []

                def fail_terminal_digest(path, *args, **kwargs):
                    nonlocal reads, opens
                    self.assertEqual(path, self.artifact_path)
                    opens += 1
                    stream = real_open(path, *args, **kwargs)
                    streams.append(stream)
                    if opens == 3:
                        proxy = MagicMock(wraps=stream)
                        proxy.__enter__.return_value = proxy
                        proxy.__exit__.side_effect = stream.__exit__

                        def read(*read_args):
                            nonlocal reads
                            reads += 1
                            if reads == digest_read:
                                injected.append(True)
                                raise OSError("terminal fingerprint read failed")
                            return stream.read(*read_args)

                        proxy.read.side_effect = read
                        return proxy
                    return stream

                with patch.object(Path, "open", autospec=True,
                                  side_effect=fail_terminal_digest):
                    self.assertEqual(self.check(iter(events), artifact), {
                        "passed": False, "reasons": ["invalid artifact"]})
                self.assertTrue(injected)
                self.assertEqual(opens, 3)
                self.assertTrue(all(stream.closed for stream in streams))
                self.assertEqual(self.artifact_path.read_bytes(), content)
                self.assertEqual((events, artifact), before)
                self.assertEqual(self.check(iter(events), artifact),
                                 {"passed": True, "reasons": []})

    def test_terminal_fingerprint_rejects_changes_after_eof_probe(self):
        real_open = Path.open
        for format, content in (
                ("html", b"<!doctype html><html><body>OK</body></html>"),
                ("markdown", b"# Agent run report\n\nBody: OK\n")):
            for change in ("size", "mtime"):
                with self.subTest(format=format, change=change):
                    self.artifact_path.write_bytes(content)
                    artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                    events = [self.note({"source": "auto", "artifact": artifact})]
                    before = deepcopy((events, artifact))
                    initial_stat = self.artifact_path.stat()
                    changed = content + b"growth" if change == "size" else content.replace(b"OK", b"NO")
                    changed_mtime = initial_stat.st_mtime_ns + (1_000_000_000 if change == "mtime" else 0)
                    streams, probes = [], []

                    def change_after_probe(path, *args, **kwargs):
                        self.assertEqual(path, self.artifact_path)
                        stream = real_open(path, *args, **kwargs)
                        streams.append(stream)
                        if len(streams) != 3:
                            return stream
                        proxy = MagicMock(wraps=stream)
                        proxy.__enter__.return_value = proxy
                        proxy.__exit__.side_effect = stream.__exit__

                        def read(size=-1):
                            data = stream.read(size)
                            if size == 1 and data == b"":
                                probes.append(stream.tell())
                                with real_open(path, "r+b") as writer:
                                    writer.write(changed)
                                os.utime(path, ns=(initial_stat.st_atime_ns, changed_mtime))
                            return data

                        proxy.read.side_effect = read
                        return proxy

                    with patch.object(Path, "open", autospec=True, side_effect=change_after_probe):
                        self.assertEqual(self.check(iter(events), artifact), {
                            "passed": False, "reasons": ["invalid artifact"]})
                    final_stat = self.artifact_path.stat()
                    self.assertEqual(probes, [len(content)])
                    self.assertEqual(len(streams), 3)
                    self.assertTrue(all(stream.closed for stream in streams))
                    self.assertEqual(final_stat.st_ino, initial_stat.st_ino)
                    self.assertEqual(final_stat.st_size, len(changed))
                    self.assertEqual(final_stat.st_mtime_ns, changed_mtime)
                    self.assertEqual(self.artifact_path.read_bytes(), changed)
                    self.assertEqual((events, artifact), before)
                    self.artifact_path.write_bytes(content)
                    self.assertEqual(self.check(iter(events), artifact),
                                     {"passed": True, "reasons": []})

    def test_terminal_fingerprint_state_failure_rejects_and_allows_retry(self):
        real_open, real_fstat = Path.open, os.fstat
        for format, content in (("html", self.artifact_bytes),
                                ("markdown", b"# Agent run report\n\nSource: auto")):
            with self.subTest(format=format):
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                streams, stat_calls, injected = [], 0, []

                def track_open(path, *args, **kwargs):
                    self.assertEqual(path, self.artifact_path)
                    stream = real_open(path, *args, **kwargs)
                    streams.append(stream)
                    return stream

                def fail_terminal_state(descriptor):
                    nonlocal stat_calls
                    stat_calls += 1
                    if stat_calls == 8:
                        self.assertEqual(os.lseek(descriptor, 0, os.SEEK_CUR), len(content))
                        injected.append(True)
                        raise OSError("terminal fingerprint state failed")
                    return real_fstat(descriptor)

                with patch.object(Path, "open", autospec=True, side_effect=track_open), patch(
                        "examples.verification_flow.os.fstat", side_effect=fail_terminal_state):
                    self.assertEqual(self.check(iter(events), artifact), {
                        "passed": False, "reasons": ["invalid artifact"]})
                self.assertTrue(injected)
                self.assertEqual(stat_calls, 8)
                self.assertEqual(len(streams), 3)
                self.assertTrue(all(stream.closed for stream in streams))
                self.assertEqual(self.artifact_path.read_bytes(), content)
                self.assertEqual((events, artifact), before)
                self.assertEqual(self.check(iter(events), artifact),
                                 {"passed": True, "reasons": []})

    def test_same_size_file_identity_change_between_stat_and_open_is_rejected(self):
        replacement = self.root / "replacement.html"
        replacement.write_bytes(self.artifact_bytes)
        real_open = Path.open
        streams = []

        def open_replacement(path, *args, **kwargs):
            self.assertEqual(path, self.artifact_path)
            stream = real_open(replacement, *args, **kwargs)
            streams.append(stream)
            return stream

        events = [self.good()]
        before = deepcopy((events, self.ARTIFACT))
        with patch.object(Path, "open", autospec=True, side_effect=open_replacement):
            self.assertEqual(self.check(events), {
                "passed": False,
                "reasons": ["invalid artifact", "invalid note artifact"]})
        self.assertEqual(len(streams), 2)
        self.assertTrue(all(stream.closed for stream in streams))
        self.assertEqual((events, self.ARTIFACT), before)
        self.assertEqual(self.artifact_path.read_bytes(), self.artifact_bytes)
        self.assertEqual(replacement.read_bytes(), self.artifact_bytes)
        self.assertEqual(self.check(events), {"passed": True, "reasons": []})

    def test_same_size_mtime_change_between_stat_and_open_is_rejected(self):
        real_open = Path.open
        for format, content, original, replacement in (
                ("html", b"<!doctype html><html><body>OK</body></html>", b"OK", b"NO"),
                ("markdown", b"# Agent run report\n\nBody: OK\n", b"OK", b"NO")):
            with self.subTest(format=format):
                self.artifact_path.write_bytes(content)
                artifact = dict(self.ARTIFACT, format=format, bytes_written=len(content))
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                streams, mutated = [], [False]

                def mutate_before_open(path, *args, **kwargs):
                    self.assertEqual(path, self.artifact_path)
                    if not mutated[0]:
                        old_stat = os.stat(path)
                        with real_open(path, "r+b") as writer:
                            writer.seek(content.index(original))
                            writer.write(replacement)
                        os.utime(path, ns=(old_stat.st_atime_ns,
                                          old_stat.st_mtime_ns + 1_000_000_000))
                        mutated[0] = True
                    stream = real_open(path, *args, **kwargs)
                    streams.append(stream)
                    return stream

                with patch.object(Path, "open", autospec=True,
                                  side_effect=mutate_before_open):
                    self.assertEqual(self.check(events, artifact), {
                        "passed": False, "reasons": ["invalid artifact"]})
                self.assertTrue(mutated[0])
                self.assertEqual(len(streams), 2)
                self.assertTrue(all(stream.closed for stream in streams))
                self.assertEqual((events, artifact), before)
                self.assertEqual(self.artifact_path.read_bytes(),
                                 content.replace(original, replacement))
                self.artifact_path.write_bytes(content)
                self.assertEqual(self.check(iter(events), artifact),
                                 {"passed": True, "reasons": []})

    def test_path_resolution_failures_reject_before_open_and_allow_retry(self):
        real_resolve = Path.resolve
        events = [self.good()]
        before = deepcopy((events, self.ARTIFACT))
        for failing_path in (Path.cwd(), self.artifact_path):
            for error in (PermissionError, RuntimeError, ValueError):
                def fail_resolve(path, *args, **kwargs):
                    if path == failing_path:
                        raise error("path resolution failed")
                    return real_resolve(path, *args, **kwargs)

                with self.subTest(path=failing_path, error=error):
                    with patch.object(Path, "resolve", autospec=True,
                                      side_effect=fail_resolve), patch.object(Path, "open") as opener:
                        self.assertEqual(self.check(events), {
                            "passed": False,
                            "reasons": ["invalid artifact", "invalid note artifact"]})
                        opener.assert_not_called()
                    self.assertEqual((events, self.ARTIFACT), before)
                    self.assertEqual(self.artifact_path.read_bytes(), self.artifact_bytes)
                    self.assertEqual(self.check(events), {"passed": True, "reasons": []})

    @unittest.skipUnless(os.name == "posix", "symlink loops require POSIX")
    def test_real_symlink_loops_reject_before_open_without_affecting_valid_links(self):
        # Retain the fixture to honor the no-file-deletion constraint.
        directory = Path(tempfile.mkdtemp(prefix=".delivery-audit-links-", dir=Path.cwd()))
        targets = {"self.html": "self.html", "first.html": "second.html",
                   "second.html": "first.html", "loop-dir": "loop-dir",
                   "valid.html": "report.html"}
        for name, target in targets.items():
            (directory / name).symlink_to(target, target_is_directory=name == "loop-dir")
        report = directory / "report.html"
        report.write_bytes(self.artifact_bytes)
        for name in ("self.html", "first.html", "second.html", "loop-dir/report.html"):
            with self.subTest(path=name):
                artifact = dict(self.ARTIFACT, path=(directory / name).relative_to(
                    Path.cwd()).as_posix())
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                with patch.object(Path, "open") as opener:
                    self.assertEqual(self.check(events, artifact), {
                        "passed": False,
                        "reasons": ["invalid artifact", "invalid note artifact"]})
                    opener.assert_not_called()
                self.assertEqual((events, artifact), before)
        valid = dict(self.ARTIFACT, path=(directory / "valid.html").relative_to(
            Path.cwd()).as_posix())
        self.assertEqual(self.check([self.note({"source": "auto", "artifact": valid})],
                                    valid), {"passed": True, "reasons": []})
        self.assertEqual(report.read_bytes(), self.artifact_bytes)
        for name, target in targets.items():
            self.assertEqual(os.readlink(directory / name), target)

    @unittest.skipUnless(os.name == "posix", "symlink fixtures require POSIX")
    def test_dangling_symlinks_pass_after_target_generation_without_replacing_links(self):
        # Retain fixtures rather than delete links or generated reports.
        directory = Path(tempfile.mkdtemp(prefix=".delivery-audit-dangling-", dir=Path.cwd()))
        for name, destination, is_directory in (("alias.html", "generated.html", False),
                                                 ("reports", "generated", True)):
            with self.subTest(link=name):
                link = directory / name
                link.symlink_to(destination, target_is_directory=is_directory)
                inode = link.lstat().st_ino
                target = directory / destination
                entry = link / "run.html" if is_directory else link
                artifact = dict(self.ARTIFACT, path=entry.relative_to(Path.cwd()).as_posix())
                events = [self.note({"source": "auto", "artifact": artifact})]
                before = deepcopy((events, artifact))
                self.assertTrue(link.is_symlink())
                self.assertFalse(target.exists())
                with patch.object(Path, "open") as opener:
                    self.assertEqual(self.check(events, artifact), {
                        "passed": False,
                        "reasons": ["invalid artifact", "invalid note artifact"]})
                    opener.assert_not_called()
                self.assertFalse(target.exists())
                if is_directory:
                    target.mkdir()
                    target = target / "run.html"
                target.write_bytes(self.artifact_bytes)
                self.assertEqual(self.check(events, artifact), {"passed": True, "reasons": []})
                self.assertEqual((events, artifact), before)
                self.assertEqual(target.read_bytes(), self.artifact_bytes)
                self.assertEqual(link.lstat().st_ino, inode)
                self.assertEqual(os.readlink(link), destination)

    @unittest.skipUnless(os.name == "posix", "symlink fixtures require POSIX")
    def test_symlink_to_directory_is_rejected_as_nonfile_artifact(self):
        # Retain this fixture to honor the no-file-deletion constraint.
        fixture = Path(tempfile.mkdtemp(prefix=".delivery-audit-directory-", dir=Path.cwd()))
        directory = fixture / "report-directory"
        directory.mkdir()
        contained = directory / "run.html"
        contained.write_bytes(self.artifact_bytes)
        link = fixture / "report.html"
        link.symlink_to(directory.name, target_is_directory=True)
        artifact = dict(self.ARTIFACT, path=link.relative_to(Path.cwd()).as_posix(),
                        bytes_written=directory.stat().st_size)
        events = [self.note({"source": "auto", "artifact": artifact})]
        before = deepcopy((events, artifact))
        with patch.object(Path, "open") as opener:
            self.assertEqual(self.check(events, artifact), {
                "passed": False,
                "reasons": ["invalid artifact", "invalid note artifact"]})
            opener.assert_not_called()
        self.assertEqual((events, artifact), before)
        self.assertTrue(link.is_symlink())
        self.assertEqual(os.readlink(link), directory.name)
        self.assertEqual(contained.read_bytes(), self.artifact_bytes)
        valid = dict(self.ARTIFACT, path=(link / "run.html").relative_to(Path.cwd()).as_posix())
        self.assertEqual(self.check([self.note({"source": "auto", "artifact": valid})], valid),
                         {"passed": True, "reasons": []})

    @unittest.skipUnless(os.name == "posix", "symlink chains require POSIX")
    def test_relative_symlink_chain_ending_at_project_file_passes_unchanged(self):
        fixture = Path(tempfile.mkdtemp(prefix=".delivery-audit-chain-", dir=Path.cwd()))
        report = fixture / "report.html"
        report.write_bytes(self.artifact_bytes)
        links = ((fixture / "alias-one.html", "alias-two.html"),
                 (fixture / "alias-two.html", "alias-three.html"),
                 (fixture / "alias-three.html", "report.html"))
        for link, target in links:
            link.symlink_to(target)
        artifact = dict(self.ARTIFACT, path=links[0][0].relative_to(Path.cwd()).as_posix())
        events = [self.note({"source": "auto", "artifact": artifact})]
        before = deepcopy((events, artifact))
        self.assertEqual(self.check(events, artifact), {"passed": True, "reasons": []})
        self.assertEqual((events, artifact), before)
        self.assertEqual(report.read_bytes(), self.artifact_bytes)
        for link, target in links:
            self.assertTrue(link.is_symlink())
            self.assertEqual(os.readlink(link), target)

    @unittest.skipUnless(os.name == "posix", "symlink chain fixtures require POSIX")
    def test_resolved_symlink_escape_is_rejected_then_internal_target_passes(self):
        fixture = Path(tempfile.mkdtemp(prefix=".delivery-audit-escape-", dir=Path.cwd()))
        report = fixture / "report.html"
        report.write_bytes(self.artifact_bytes)
        first = fixture / "alias-one.html"
        second = fixture / "alias-two.html"
        second.symlink_to(report.name)
        first.symlink_to(second.name)
        artifact = dict(self.ARTIFACT, path=first.relative_to(Path.cwd()).as_posix())
        events = [self.note({"source": "auto", "artifact": artifact})]
        before = deepcopy((events, artifact))
        real_resolve = Path.resolve
        resolved_entry = Path.cwd() / artifact["path"]

        def resolve_as_outside(path, *args, **kwargs):
            if path == resolved_entry:
                return Path("/outside-project/report.html")
            return real_resolve(path, *args, **kwargs)

        with patch.object(Path, "resolve", autospec=True, side_effect=resolve_as_outside), \
                patch.object(Path, "open") as opener:
            self.assertEqual(self.check(events, artifact), {
                "passed": False,
                "reasons": ["invalid artifact", "invalid note artifact"]})
            opener.assert_not_called()
        self.assertEqual((events, artifact), before)
        for link, destination in ((first, second.name), (second, report.name)):
            self.assertEqual(os.readlink(link), destination)
        self.assertEqual(self.check(events, artifact), {"passed": True, "reasons": []})
        self.assertEqual(report.read_bytes(), self.artifact_bytes)

    @unittest.skipUnless(hasattr(os, "link"), "hard links are unavailable")
    def test_project_local_hard_link_is_valid_and_preserves_both_names(self):
        alias = self.root / "report-alias.html"
        os.link(self.artifact_path, alias)
        artifact = dict(self.ARTIFACT, path=alias.relative_to(Path.cwd()).as_posix())
        delivery_note = self.note({"source": "auto", "artifact": artifact})
        events = [delivery_note, deepcopy(delivery_note)]
        before = deepcopy((events, artifact))
        original_stat, alias_stat = self.artifact_path.stat(), alias.stat()
        self.assertEqual((alias_stat.st_dev, alias_stat.st_ino),
                         (original_stat.st_dev, original_stat.st_ino))
        self.assertEqual(self.check(events, artifact), {"passed": True, "reasons": []})
        self.assertEqual((events, artifact), before)
        self.assertEqual(self.artifact_path.read_bytes(), self.artifact_bytes)
        self.assertEqual(alias.read_bytes(), self.artifact_bytes)

    @unittest.skipUnless(hasattr(os, "link"), "hard links are unavailable")
    def test_hard_link_note_must_match_delivery_path_metadata(self):
        alias = self.root / "reported-alias.html"
        os.link(self.artifact_path, alias)
        note_artifact = dict(self.ARTIFACT,
                             path=alias.relative_to(Path.cwd()).as_posix())
        events = [self.good(), self.note({"source": "auto", "artifact": note_artifact})]
        before = deepcopy((events, self.ARTIFACT, note_artifact))
        self.assertEqual((self.artifact_path.stat().st_ino, alias.stat().st_ino),
                         (self.artifact_path.stat().st_ino,) * 2)
        self.assertEqual(self.check(events, self.ARTIFACT),
                         {"passed": False, "reasons": ["artifact mismatch"]})
        self.assertEqual((events, self.ARTIFACT, note_artifact), before)
        self.assertEqual(self.artifact_path.read_bytes(), self.artifact_bytes)
        self.assertEqual(alias.read_bytes(), self.artifact_bytes)

    def test_duplicate_note_fields_cannot_override_conflicting_delivery_data(self):
        good = self.good()
        raw = good["msg"]
        variants = [
            '{"source":"untrusted",' + raw[1:],
            '{"s\\u006furce":"untrusted",' + raw[1:],
            raw.replace('"path":', '"path":"../outside.html","path":', 1),
            raw.replace('"bytes_written":', '"bytes_written":999,"bytes_written":', 1),
        ]
        for value in variants:
            with self.subTest(value=value):
                self.assertEqual(json.loads(value), json.loads(raw))
                for events in ([{"type": "note", "msg": value}],
                               [good, {"type": "note", "msg": value}]):
                    before = deepcopy(events)
                    result = self.check(events)
                    self.assertFalse(result["passed"])
                    self.assertIn("note is not JSON", result["reasons"])
                    self.assertEqual(events, before)

    def test_unique_note_fields_can_be_reordered_and_escaped(self):
        payload = {"artifact": dict(reversed(list(self.ARTIFACT.items()))),
                   "source": "auto"}
        note = self.note(payload)
        note["msg"] = note["msg"].replace('"source"', '"s\\u006furce"')
        self.assertEqual(self.check([note]), {"passed": True, "reasons": []})

    def test_unknown_metadata_duplicate_fields_reject_without_fallback(self):
        good = self.good()
        for metadata in ('{"review":"pending","review":"complete"}',
                         r'{"review":"pending","rev\u0069ew":"complete"}',
                         '[{"review":"pending","review":"complete"}]'):
            with self.subTest(metadata=metadata):
                raw = '{"metadata":' + metadata + ',' + good["msg"][1:]
                bad = {"type": "note", "msg": raw}
                unique = self.note(json.loads(raw))
                for candidate, expected in (
                        (bad, {"passed": False, "reasons": ["note is not JSON"]}),
                        (unique, {"passed": True, "reasons": []})):
                    events = [good, candidate, good]
                    before = deepcopy((events, self.ARTIFACT))
                    self.assertEqual(self.check(iter(events)), expected)

                    def interrupted():
                        yield from events
                        raise OSError("blackboard stream closed")

                    self.assertEqual(self.check(interrupted()), {
                        "passed": False,
                        "reasons": expected["reasons"] + ["invalid events"]})
                    self.assertEqual((events, self.ARTIFACT), before)

    def test_excessively_nested_note_returns_rejection_without_fallback(self):
        depth = max(10000, sys.getrecursionlimit() + 100)
        nested = "[" * depth + "0" + "]" * depth
        for raw in (nested, '{"extra":' + nested + "}"):
            for prior in (False, True):
                with self.subTest(object_payload=raw.startswith("{"), prior=prior):
                    events = ([self.good()] if prior else []) + [
                        {"type": "note", "msg": raw}]
                    before = deepcopy(events)
                    result = self.check(events)
                    self.assertFalse(result["passed"])
                    self.assertIn("note is not JSON", result["reasons"])
                    self.assertEqual(events, before)

    def test_moderately_nested_unrelated_note_remains_valid(self):
        extra = "ok"
        for _ in range(20):
            extra = [extra]
        self.assertEqual(self.check([self.good(), self.note({"extra": extra})]),
                         {"passed": True, "reasons": []})

    def test_nonstandard_json_constants_reject_but_quoted_text_is_valid(self):
        for token in ("NaN", "Infinity", "-Infinity"):
            for delivery in (False, True):
                with self.subTest(token=token, delivery=delivery):
                    base = self.good()["msg"] if delivery else "{}"
                    raw = '{"extra":[' + token + "]" + (
                        "," + base[1:] if delivery else "}")
                    events = [self.good(), {"type": "note", "msg": raw}]
                    before = deepcopy(events)
                    result = self.check(events)
                    self.assertFalse(result["passed"])
                    self.assertIn("note is not JSON", result["reasons"])
                    self.assertEqual(events, before)
            valid = self.note({"extra": token, "value": 1.25, "none": None})
            self.assertEqual(self.check([self.good(), valid]),
                             {"passed": True, "reasons": []})

    def test_float_overflow_in_nested_note_is_rejected_without_fallback(self):
        for token in ("1e400", "-1e400"):
            for delivery in (False, True):
                with self.subTest(token=token, delivery=delivery):
                    base = self.good()["msg"] if delivery else "{}"
                    raw = '{"extra":{"values":[' + token + "]}" + (
                        "," + base[1:] if delivery else "}")
                    events = [self.good(), {"type": "note", "msg": raw}]
                    before = deepcopy(events)
                    result = self.check(events)
                    self.assertFalse(result["passed"])
                    self.assertIn("note is not JSON", result["reasons"])
                    self.assertEqual(events, before)
        valid = self.note({"extra": [1e300, -1e300, 1e-300, "1e400"]})
        self.assertEqual(self.check([self.good(), valid]),
                         {"passed": True, "reasons": []})
