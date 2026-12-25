"""Deterministic source locks for the smart-hundo scan change.

This is intentionally static: it protects existing save/copy behavior and the
production routing/persistence boundaries without requiring an API key, browser,
or network request.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Callable


ROOT = Path(__file__).resolve().parents[1]
INDEX_HTML = ROOT / "index.html"
SMART_HUNDO_HELPERS = ROOT / "smart-hundo-helpers.js"
SMART_HUNDO_VISUAL_RULES = ROOT / "smart-hundo-visual-rules.js"
TRAINER_TEAM_HELPERS = ROOT / "trainer-team-helpers.js"
SOLD_ACCOUNT_CLEANUP = ROOT / "sold-account-cleanup.js"
SOLD_CLEANUP_TEST = ROOT / "tests" / "sold-account-cleanup.test.js"
APPS_SCRIPT_LOGIC = ROOT / "apps-script" / "sold-reconcile-logic.js"
APPS_SCRIPT_HANDLER = ROOT / "apps-script" / "hourly-sold-reconcile.gs"
APPS_SCRIPT_README = ROOT / "apps-script" / "README.md"
MANUAL_V2_ACCEPTANCE_DOC = ROOT / "docs" / "manual-tests" / "smart-hundo-state-pipeline-v2.md"
MANUAL_V1_FORM_ACCEPTANCE_DOC = ROOT / "docs" / "manual-tests" / "smart-hundo-form-recognition-v1.md"
FORM_VERIFIER_MANUAL_ACCEPTANCE_DOC = ROOT / "docs" / "manual-tests" / "smart-hundo-crop-form-verifier-v2.md"
# These snapshots intentionally move when the ordinary prompt contract is
# deliberately revised. Includes item tile classification and field-specific extraction.
CLASSIFICATION_PROMPT_HASH = "5e1091f91d5f7c7bd56c2bd0f968421c0b5dd89e971d6f3198da0cfeba10425f"
CLASSIFICATION_PROMPT_LENGTH = 4730
EXTRACTION_PROMPT_HASH = "0749dda0109499e8b2cabe5a51e9f6f44dca66cbb9ec5bec48d71bc6efc49507"
EXTRACTION_PROMPT_LENGTH = 10013
RESIZED_IMAGE_FUNCTION_HASH = "c4baf69d9b7a67771b356642bf549806254fe48a676952986150eb616a93daf4"
RESIZED_IMAGE_FUNCTION_LENGTH = 1276
# V97 deliberately adds server-side edit/price timestamps and awaits the edit write.
SAVE_ACCOUNT_HASH = "53f0e073941274ff5936320c7ca7a68dd328fde4af53d34c36d1d3f08400289a"
SAVE_ACCOUNT_LENGTH = 14766
NEW_ITEM_HASH = "38dc422adcd809710fdbf6040972e7e26c2ee0de63e3a433e779963b412daf1b"
NEW_ITEM_LENGTH = 1745
GENERATE_TEXT_HASH = "458872b462d197fd3cdc613200d4ae98a053bdbf5fff0a54838a33927e8fdb81"
GENERATE_TEXT_LENGTH = 4642
HUNDO_COUNT_HELPERS_HASH = "86537cfe41bb72af6aedd209bd5d1443911701ce322890cf624657dd74c2883a"
HUNDO_COUNT_HELPERS_LENGTH = 5041
HUNDO_COUNT_SCHEMA_HASH = "98a1d9191cf3aef23a34b2613edace96db7ae0664e9a26e422ef63c91e60eac5"
HUNDO_COUNT_SCHEMA_LENGTH = 1128
HUNDO_COUNT_PROMPT_HASH = "d93623450e28e7da3672ed22cd9b5c4b7a2f6d2cdb5609e58f4637a92e33b307"
HUNDO_COUNT_PROMPT_LENGTH = 856
TRAINER_TEAM_HELPERS_HASH = "bb34294f7f5359292add2cb930f73250b5eb91e5037f90e9fefd63e3c193aa18"
TRAINER_TEAM_HELPERS_LENGTH = 12158
SMART_HUNDO_SCHEMA_HASH = "627b5f750fd348ec1eb55a6a0e0014bb89cc8f026f4e210faa71eb4ac9bb51df"
SMART_HUNDO_SCHEMA_LENGTH = 13698


def normalized_source(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")


def source_span(source: str, start: str, end: str, label: str, *, include_end: bool) -> str:
    start_index = source.find(start)
    if start_index < 0:
        raise AssertionError(f"{label}: start marker not found: {start!r}")
    end_index = source.find(end, start_index + len(start))
    if end_index < 0:
        raise AssertionError(f"{label}: end marker not found: {end!r}")
    return source[start_index:end_index + len(end) if include_end else end_index]


def ordinary_function_span(source: str, start: str, label: str) -> str:
    """Return one top-level ordinary function, excluding later V2-only helpers."""
    start_index = source.find(start)
    if start_index < 0:
        raise AssertionError(f"{label}: start marker not found: {start!r}")
    end_match = re.search(r"\n        (?:const|window\.)", source[start_index + len(start):])
    if not end_match:
        raise AssertionError(f"{label}: following declaration not found")
    end_index = start_index + len(start) + end_match.start()
    return source[start_index:end_index]


def assert_snapshot(name: str, value: str, expected_hash: str, expected_length: int | None = None) -> None:
    actual_length = len(value)
    actual_hash = hashlib.sha256(value.encode("utf-8")).hexdigest()
    if actual_hash != expected_hash:
        raise AssertionError(
            f"{name}: expected SHA-256 {expected_hash}, got {actual_hash} (length {actual_length})"
        )
    if expected_length is not None and actual_length != expected_length:
        raise AssertionError(f"{name}: expected length {expected_length}, got {actual_length}")


def require_fragment(source: str, fragment: str, label: str) -> None:
    if fragment not in source:
        raise AssertionError(f"{label}: missing required source fragment {fragment!r}")


def require_occurrences(source: str, fragment: str, minimum: int, label: str) -> None:
    actual = source.count(fragment)
    if actual < minimum:
        raise AssertionError(
            f"{label}: expected at least {minimum} occurrences of {fragment!r}, got {actual}"
        )


def assert_forbidden(source: str, forbidden: tuple[str, ...], label: str) -> None:
    for term in forbidden:
        if term in source:
            raise AssertionError(f"{label}: forbidden source fragment {term!r} is present")


def assert_no_patch_if_match(source: str, label: str) -> None:
    patch_then_if_match = re.search(
        r"(?is)\bpatch\b[\s\S]{0,600}\bIf-Match\b",
        source,
    )
    if_match_then_patch = re.search(
        r"(?is)\bIf-Match\b[\s\S]{0,600}\bpatch\b",
        source,
    )
    if patch_then_if_match or if_match_then_patch:
        raise AssertionError(f"{label}: Firebase conditional reconciliation combines PATCH and If-Match")


def assert_source_order(source: str, first: str, second: str, label: str) -> None:
    first_index = source.find(first)
    second_index = source.find(second)
    if first_index < 0 or second_index < 0 or second_index <= first_index:
        raise AssertionError(f"{label}: expected {first!r} before {second!r}")


def assert_forbidden_identifiers(source: str, forbidden: tuple[str, ...], label: str) -> None:
    for identifier in forbidden:
        if re.search(rf"(?<![\w$]){re.escape(identifier)}(?![\w$])", source):
            raise AssertionError(f"{label}: forbidden identifier {identifier!r} is present")


def assert_manual_v1_form_acceptance_doc() -> None:
    if not MANUAL_V1_FORM_ACCEPTANCE_DOC.is_file():
        raise AssertionError(f"manual V1 form acceptance document does not exist: {MANUAL_V1_FORM_ACCEPTANCE_DOC}")
    document = normalized_source(MANUAL_V1_FORM_ACCEPTANCE_DOC)
    require_fragment(
        document,
        "mocked browser tests verify data flow and validation boundaries only; they do not prove visual-recognition accuracy on real images",
        "manual acceptance document",
    )
    expected_header = [
        "full commit SHA", "anonymized screenshot ID", "visible label", "base_species",
        "raw form_id", "form confidence", "form evidence", "effective form_id",
        "canonical official name", "final pokemon_list", "pass/fail", "failure summary",
    ]
    expected_sections = {
        "A. standard Articuno vs Galarian Articuno": [("急凍鳥", "articuno_standard / articuno_galarian")],
        "B. standard Zapdos vs Galarian Zapdos": [("閃電鳥", "zapdos_standard / zapdos_galarian")],
        "C. standard Moltres vs Galarian Moltres": [("火焰鳥", "moltres_standard / moltres_galarian")],
        "D. standard Zacian vs Crowned Zacian": [("蒼響", "zacian_standard / zacian_crowned")],
        "E. standard Zamazenta vs Crowned Zamazenta": [("藏瑪然特", "zamazenta_standard / zamazenta_crowned")],
        "F. standard Dialga vs Origin Dialga": [("帝牙盧卡", "dialga_standard / dialga_origin")],
        "G. standard Palkia vs Origin Palkia": [("帕路奇亞", "palkia_standard / palkia_origin")],
        "H. all three Zygarde forms": [
            ("基格爾德", "zygarde_10"), ("基格爾德", "zygarde_50"), ("基格爾德", "zygarde_complete"),
        ],
        "I. all three supported Necrozma forms": [
            ("奈克洛茲瑪", "necrozma_base"),
            ("奈克洛茲瑪", "necrozma_dusk_mane"),
            ("奈克洛茲瑪", "necrozma_dawn_wings"),
        ],
        "J. all three Kyurem forms": [
            ("酋雷姆", "kyurem_base"), ("酋雷姆", "kyurem_white"), ("酋雷姆", "kyurem_black"),
        ],
        "K. 蒼響 / 奈克洛茲瑪 / 伽勒爾火焰鳥": [
            ("蒼響 / 奈克洛茲瑪 / 火焰鳥", "zacian_standard / necrozma_base / moltres_galarian"),
        ],
    }

    def table_cells(line: str) -> list[str]:
        return [cell.strip() for cell in line.strip().strip("|").split("|")]

    section_names = list(expected_sections)
    for section_index, (section_name, expected_rows) in enumerate(expected_sections.items()):
        marker = f"## {section_name}"
        section_start = document.find(marker)
        if section_start < 0:
            raise AssertionError(f"manual acceptance document: missing section {section_name!r}")
        next_marker = f"## {section_names[section_index + 1]}" if section_index + 1 < len(section_names) else None
        section_end = document.find(next_marker, section_start) if next_marker else len(document)
        section = document[section_start:section_end]
        table_lines = [line.strip() for line in section.splitlines() if line.strip().startswith("|")]
        if len(table_lines) != len(expected_rows) + 2:
            raise AssertionError(
                f"manual acceptance document: section {section_name!r} must have one header, one separator, "
                f"and {len(expected_rows)} result rows"
            )
        if table_cells(table_lines[0]) != expected_header:
            raise AssertionError(f"manual acceptance document: section {section_name!r} has incorrect columns")
        separator = table_cells(table_lines[1])
        if len(separator) != len(expected_header) or any(cell != "---" for cell in separator):
            raise AssertionError(f"manual acceptance document: section {section_name!r} has an invalid separator row")
        for row_index, ((expected_species, expected_form), line) in enumerate(zip(expected_rows, table_lines[2:]), start=1):
            cells = table_cells(line)
            if len(cells) != len(expected_header):
                raise AssertionError(
                    f"manual acceptance document: section {section_name!r} row {row_index} must have 12 columns"
                )
            if cells[3:5] != [expected_species, expected_form]:
                raise AssertionError(
                    f"manual acceptance document: section {section_name!r} row {row_index} has wrong species/form"
                )
            for cell_index in (0, 1, 2, 5, 6, 7, 8, 9, 10, 11):
                if cells[cell_index] != "待人工執行":
                    raise AssertionError(
                        f"manual acceptance document: section {section_name!r} row {row_index} "
                        f"column {expected_header[cell_index]!r} must remain pending"
                    )


def assert_manual_v2_acceptance_doc() -> None:
    if not MANUAL_V2_ACCEPTANCE_DOC.is_file():
        raise AssertionError(f"manual V2 acceptance document does not exist: {MANUAL_V2_ACCEPTANCE_DOC}")
    document = normalized_source(MANUAL_V2_ACCEPTANCE_DOC)
    for fragment in (
        "hundo_leg=3\npokemon_list=鳳王,哲爾尼亞斯,雷吉奇卡斯",
        "藏瑪然特*2,拉帝亞斯,蒼響,固拉多,酋雷姆",
        "鳳王*2,閃電鳥,蒼響,蓋歐卡,炎帝",
        "12+ full/partial cards all represented",
        "strong two-card overlap removed; legitimate duplicates retained",
        "固拉多*3",
        "固拉多,色違固拉多,特別背卡固拉多",
    ):
        require_fragment(document, fragment, "manual acceptance document")


def assert_form_verifier_manual_acceptance_doc() -> None:
    if not FORM_VERIFIER_MANUAL_ACCEPTANCE_DOC.is_file():
        raise AssertionError(f"form verifier manual acceptance document does not exist: {FORM_VERIFIER_MANUAL_ACCEPTANCE_DOC}")
    document = normalized_source(FORM_VERIFIER_MANUAL_ACCEPTANCE_DOC)
    for fragment in (
        "all 23 forms", "Articuno", "Zapdos", "Moltres", "Zacian", "Zamazenta",
        "Dialga", "Palkia", "Zygarde", "Necrozma", "Kyurem", "CP3282",
        "zamazenta_standard", "藏瑪然特", "待確認（CP3282）", "Crowned Shield",
        "ceil(unresolved_eligible_candidates / 6)", "NOT RUN",
    ):
        require_fragment(document, fragment, "form verifier manual acceptance document")
    if "data:image/" in document or "base64," in document:
        raise AssertionError("form verifier manual acceptance document must not contain image data")


def assert_task7_safe_diagnostics_and_status(source: str, helpers_source: str) -> None:
    diagnostics = source_span(
        helpers_source,
        "    const diagnosticCard =",
        "\n\n    const validateSmartHundoStructure =",
        "smart diagnostics shaper and card allowlist",
        include_end=False,
    )
    for fragment in (
        "primary_form_id", "primary_effective_form_id", "primary_form_confidence",
        "card_bbox", "pokemon_bbox", "bbox_confidence", "bbox_visibility", "crop_source_size",
        "contact_sheet_id", "tile_id", "verified_form_id", "verification_confidence",
        "verification_evidence", "target_candidate_count", "target_verified_count",
        "target_review_card_count", "contact_sheet_count", "verifier_request_count",
        "form_verify_model",
    ):
        require_fragment(diagnostics, fragment, "Task 7 safe diagnostics")
    assert_forbidden_identifiers(diagnostics, ("apiKey", "dataUrl", "request", "response", "payload", "headers", "File"), "Task 7 diagnostics")
    for fragment in (
        "form_crop_missing", "form_crop_not_clear", "form_crop_too_small",
        "form_verifier_uncertain", "form_verifier_low_confidence", "form_verifier_species_mismatch",
        "form_verifier_evidence_mismatch", "form_verifier_invalid_result",
        "form_verifier_structural_incomplete", "form_verification_request_failed",
    ):
        require_fragment(helpers_source, fragment, "Task 7 review-reason contract")
    for fragment in (
        "百神掃描完成：辨識${recognizedCount}張卡片；型態複核${targetVerifiedCount}張",
        "百神掃描完成：辨識${recognizedCount}張卡片；${targetReviewCardCount}張型態需人工確認",
        "百神清單已完成部分辨識；特殊型態複核失敗，請人工確認",
    ):
        require_fragment(source, fragment, "Task 7 status contract")


def assert_hundo_form_schema(smart_schema: str) -> None:
    expected_form_ids = [
        "not_applicable", "uncertain", "unsupported",
        "articuno_standard", "articuno_galarian",
        "zapdos_standard", "zapdos_galarian",
        "moltres_standard", "moltres_galarian",
        "zacian_standard", "zacian_crowned",
        "zamazenta_standard", "zamazenta_crowned",
        "dialga_standard", "dialga_origin",
        "palkia_standard", "palkia_origin",
        "zygarde_10", "zygarde_50", "zygarde_complete",
        "necrozma_base", "necrozma_dusk_mane", "necrozma_dawn_wings",
        "kyurem_base", "kyurem_white", "kyurem_black",
    ]
    match = re.search(
        r"form_id:\s*\{\s*type:\s*'string',\s*enum:\s*\[(.*?)\]\s*\}",
        smart_schema,
        flags=re.DOTALL,
    )
    if not match:
        raise AssertionError("form_id enum is missing")
    actual_form_ids = re.findall(r"'([^']+)'", match.group(1))
    if actual_form_ids != expected_form_ids:
        raise AssertionError(f"form_id enum must contain exactly 26 IDs, got {actual_form_ids!r}")
    if "maxItems" in smart_schema:
        raise AssertionError("smart hundo cards must not impose maxItems")
    for field in ("base_species", "form_id", "form_confidence", "form_evidence"):
        require_fragment(smart_schema, f"{field}:", "smart hundo form schema")


def assert_script_before_module(source: str, script_name: str) -> None:
    script_marker = f'<script src="{script_name}"></script>'
    script_index = source.find(script_marker)
    module_index = source.find('<script type="module">')
    if script_index < 0:
        raise AssertionError(f"missing required script {script_marker!r}")
    if module_index < 0:
        raise AssertionError("module script marker is missing")
    if script_index >= module_index:
        raise AssertionError(f"{script_name} must load before the module script")


def assert_trainer_diagnostics_and_logging_are_safe(source: str, console_arguments: str) -> None:
    safe_error_summary = ordinary_function_span(
        source,
        "        const safeTrainerTeamErrorSummary =",
        "safe trainer-team error summary",
    )
    diagnostics_shape = source_span(
        source,
        "                    const trainerTeamDiagnostics = {",
        "\n                    publishTrainerTeamDiagnostics(",
        "trainer-team diagnostics shape",
        include_end=False,
    )
    require_fragment(
        source,
        "console.warn('Trainer team operation failed', summary);",
        "trainer-team safe logging",
    )
    assert_forbidden_identifiers(
        "\n".join((safe_error_summary, diagnostics_shape, console_arguments)),
        (
            "apiKey", "authorization", "dataUrl", "originalDataUrl",
            "classificationDataUrl", "trainerTeamEvidenceDataUrl",
            "file", "request", "response", "headers", "body", "payload",
            "credentials", "password", "firebaseConfig", "gasUrl",
        ),
        "trainer-team diagnostics/log source",
    )
    assert_forbidden(
        "\n".join((safe_error_summary, diagnostics_shape, console_arguments)),
        (
            "Authorization", "data:image/", "File",
            "credentials", "password", "firebaseConfig", "Firebase",
            "gasUrl", "GAS",
        ),
        "trainer-team diagnostics/log source",
    )
    assert_forbidden_identifiers(console_arguments, ("error",), "console arguments")


def main() -> int:
    source = normalized_source(INDEX_HTML)
    visual_rules_source = normalized_source(SMART_HUNDO_VISUAL_RULES)
    helpers_source = normalized_source(SMART_HUNDO_HELPERS)
    trainer_helpers_source = normalized_source(TRAINER_TEAM_HELPERS)
    sold_cleanup_source = normalized_source(SOLD_ACCOUNT_CLEANUP)
    sold_cleanup_test_source = normalized_source(SOLD_CLEANUP_TEST)
    apps_script_logic_source = normalized_source(APPS_SCRIPT_LOGIC)
    apps_script_handler_source = normalized_source(APPS_SCRIPT_HANDLER)
    apps_script_readme_source = normalized_source(APPS_SCRIPT_README)
    checks: list[tuple[str, Callable[[], object]]] = []

    classification_prompt = source_span(
        source,
        "        const buildAiClassificationPrompt =",
        "\n        const buildAiExtractionPrompt =",
        "ordinary classification prompt",
        include_end=False,
    )
    extraction_prompt = source_span(
        source,
        "        const buildAiExtractionPrompt =",
        "\n        const buildSmartHundoPrompt =",
        "ordinary extraction prompt",
        include_end=False,
    )
    resized_image_function = ordinary_function_span(
        source,
        "        const fileToResizedDataUrl =",
        "ordinary resized-image function",
    )
    new_item = source_span(
        source,
        "            const newItem = {",
        "\n            };",
        "newItem literal",
        include_end=True,
    )
    generate_text = source_span(
        source,
        "        window.generateText = function() {",
        "\n        window.copyInventoryText",
        "generateText function",
        include_end=False,
    )
    auto_scan = source_span(
        source,
        "window.autoScan = async function() {",
        "\n        window.analyzeMultipleImages = window.autoScan;",
        "autoScan function",
        include_end=False,
    )
    save_account = source_span(
        source,
        "        window.saveAccountToInventory = async function() {",
        "\n        window.deleteAccount = async function",
        "Firebase/GAS save path",
        include_end=False,
    )
    bulk_repaint = source_span(
        source,
        "        window.bulkMarkAsSold = async function(btn) {",
        "\n        window.showCopyModal",
        "manual SOLD repaint fallback",
        include_end=False,
    )
    smart_schema = source_span(
        source,
        "        const HUNDO_SMART_SCHEMA = {",
        "\n        const toggleAiActionButtons =",
        "V2 smart-hundo schema",
        include_end=False,
    )
    hundo_count_helpers = source_span(
        helpers_source,
        "    const normalizeHundoCountResult =",
        "\n    const normalizeCoordinate =",
        "hundo-count helpers",
        include_end=False,
    )
    hundo_count_schema = source_span(
        source,
        "        const HUNDO_COUNT_SCHEMA = {",
        "\n        const HUNDO_SMART_SCHEMA =",
        "hundo-count schema",
        include_end=False,
    )
    hundo_count_prompt = source_span(
        source,
        "        const buildHundoCountPrompt =",
        "\n        const fileToOriginalDataUrl =",
        "hundo-count prompt",
        include_end=False,
    )
    openai_request = ordinary_function_span(
        source,
        "        const requestOpenAiJsonSchema =",
        "model-aware OpenAI request wrapper",
    )
    smart_hundo_request = ordinary_function_span(
        source,
        "        const requestSmartHundoExtractionV2 =",
        "Smart Hundo request wrapper",
    )
    safe_error_summary = source_span(
        source,
        "        const safeSmartHundoErrorSummary =",
        "\n        const parseNum =",
        "safe smart-hundo error summary",
        include_end=False,
    )
    smart_diagnostics_call = source_span(
        source,
        "                    const smartHundoDiagnostics = helpers.shapeSmartHundoDiagnostics({",
        "\n                    publishSmartHundoDiagnostics(smartSessionId, smartHundoDiagnostics);",
        "smart-hundo diagnostics call",
        include_end=False,
    )
    smart_diagnostics_shape = source_span(
        helpers_source,
        "    const diagnosticCard =",
        "\n    const validateSmartHundoStructure =",
        "smart-hundo diagnostics shape",
        include_end=False,
    )
    console_arguments = "\n".join(re.findall(
        r"console\.(?:log|warn|error)\((.*?)\);",
        source,
        flags=re.DOTALL,
    ))

    checks.extend([
        ("SOLD cleanup uses migration-safe 14-day deleteAt retention", lambda: [
            require_fragment(sold_cleanup_source, "const SOLD_ACCOUNT_RETENTION_MS = 14 * 24 * 60 * 60 * 1000;", "14-day retention constant"),
            require_fragment(sold_cleanup_source, "const needsDeleteAt = [];", "legacy deleteAt migration list"),
            require_fragment(sold_cleanup_source, "typeof value === 'number'", "strict numeric timestamp type"),
            require_fragment(sold_cleanup_source, "typeof value === 'string' && value.trim() !== ''", "numeric string timestamp type"),
            require_fragment(sold_cleanup_source, "const deleteAt = validTimestamp(item.deleteAt);", "deleteAt authority"),
            require_fragment(sold_cleanup_source, "} else if (deleteAt <= currentTime) {", "deleteAt expiration boundary"),
            assert_forbidden(sold_cleanup_source, ("needsSoldAt", "soldAt <= currentTime"), "sold cleanup helper"),
            require_fragment(sold_cleanup_test_source, "deleteAt: NOW", "deleteAt unit coverage"),
            require_fragment(sold_cleanup_test_source, "legacy-old-soldAt", "old soldAt migration coverage"),
        ]),
        ("frontend SOLD retention, restore, batch cleanup, and fallback contracts exist", lambda: [
            require_fragment(source, "const { expired, needsDeleteAt } = window.SoldAccountCleanup.planSoldAccountCleanup", "frontend deleteAt planner call"),
            require_fragment(source, "updates[`${item.uid}/deleteAt`] = now + window.SoldAccountCleanup.SOLD_ACCOUNT_RETENTION_MS;", "frontend legacy migration update"),
            require_fragment(source, "updates[item.uid] = null", "frontend Firebase null deletion"),
            require_fragment(source, "await update(inventoryRef, updates)", "frontend single multi-location update"),
            require_fragment(source, "{ status: 'sold', soldAt, deleteAt }", "frontend new sale timer fields"),
            require_fragment(source, "{ status: 'active', soldAt: null, deleteAt: null }", "frontend restore timer clearing"),
            require_fragment(source, "body: JSON.stringify({ action: 'delete', id: sheetId, accountId: item.accountId })", "frontend Sheet deletion integration"),
            require_fragment(source, "const BATCH = 10", "manual repaint fallback batch size"),
            require_fragment(source, "body: JSON.stringify({ action: 'sold', id: sheetId, accountId: item.accountId })", "manual repaint deployed request contract"),
            assert_forbidden(bulk_repaint, ("soldAt", "deleteAt"), "manual repaint timer preservation"),
            assert_forbidden(source, ("action: 'reconcileSold'", "needsSoldAt"), "frontend deployed contract"),
        ]),
        ("Apps Script hourly adapter has secure, idempotent boundaries", lambda: [
            require_fragment(apps_script_logic_source, "const SOLD_ACCOUNT_RETENTION_MS = 14 * 24 * 60 * 60 * 1000;", "Apps Script retention constant"),
            require_fragment(apps_script_logic_source, "typeof value === 'number'", "Apps Script strict timestamp type"),
            require_fragment(apps_script_logic_source, "function isFormatterReadyPropertyValue", "formatter readiness pure helper"),
            require_fragment(apps_script_logic_source, "return value === 'true';", "exact formatter readiness value"),
            require_fragment(apps_script_logic_source, "function planInventoryReconciliation(items, now)", "Apps Script inventory planner"),
            require_fragment(apps_script_logic_source, "function buildFirebaseInventoryUpdates(plan, now)", "Apps Script Firebase batch planner"),
            require_fragment(apps_script_logic_source, "function applyInventoryReconciliationToSnapshot", "complete Firebase snapshot mutation"),
            require_fragment(apps_script_logic_source, "function runConditionalSnapshotTransaction", "bounded conditional transaction helper"),
            require_fragment(apps_script_logic_source, "function mapAccountIdsToSheetRows", "Apps Script duplicate row mapping"),
            require_fragment(apps_script_logic_source, "function planHourlyTriggerInstallation", "Apps Script trigger planner"),
            require_fragment(apps_script_handler_source, "function hourlySoldReconcile()", "hourly handler"),
            require_fragment(apps_script_handler_source, "function installHourlySoldReconcileTrigger()", "trigger installer"),
            require_fragment(apps_script_handler_source, "function removeDuplicateHourlySoldReconcileTriggers()", "duplicate trigger cleanup"),
            require_fragment(apps_script_handler_source, "LockService.getScriptLock()", "overlap lock"),
            require_fragment(apps_script_handler_source, ".tryLock(1000)", "safe lock acquisition"),
            require_fragment(apps_script_handler_source, ".everyHours(1)", "hourly trigger interval"),
            require_fragment(apps_script_handler_source, "X-Firebase-ETag", "Firebase snapshot ETag"),
            require_fragment(apps_script_handler_source, "If-Match", "conditional Firebase mutation"),
            require_fragment(apps_script_handler_source, "fetchFirebaseJson_(config, 'inventory.json', 'put'", "complete Firebase PUT"),
            require_fragment(apps_script_handler_source, "MAX_FIREBASE_RECONCILIATION_ATTEMPTS = 3", "bounded Firebase retry count"),
            require_fragment(apps_script_handler_source, "status === 412", "Firebase conflict handling"),
            require_fragment(apps_script_handler_source, "function reconcileSheetAfterFirebaseCommit_", "post-commit Sheet ordering boundary"),
            assert_source_order(
                apps_script_handler_source,
                "var reconciliation = reconcileFirebaseWithRetry_(config);",
                "var sheetResult = reconcileSheetAfterFirebaseCommit_(config, attempt);",
                "Firebase commit before Sheet side effects",
            ),
            require_fragment(apps_script_handler_source, "function isSoldFormatterReady_", "formatter readiness gate"),
            require_fragment(apps_script_handler_source, "getProperty('SOLD_FORMATTER_READY')", "formatter readiness property"),
            require_fragment(apps_script_handler_source, "SoldReconcileLogic.isFormatterReadyPropertyValue(ready)", "exact formatter readiness value"),
            require_fragment(apps_script_handler_source, "SOLD_SHEET_DELETE_QUEUE", "Sheet deletion retry queue"),
            require_fragment(apps_script_handler_source, "FIREBASE_DATABASE_URL", "Firebase URL Script Property"),
            require_fragment(apps_script_handler_source, "FIREBASE_AUTH_TOKEN", "Firebase server credential Script Property"),
            require_fragment(apps_script_handler_source, "PropertiesService.getScriptProperties()", "Script Properties access"),
            require_fragment(apps_script_handler_source, "function applySoldFormattingBatch", "formatter adapter boundary"),
            require_fragment(apps_script_handler_source, "applyExistingSoldFormattingBatch", "existing formatter delegation hook"),
            assert_forbidden(apps_script_handler_source, ("AIzaSy", "function doPost", "apiKey:", "patchFirebaseInventory_", "method: 'patch'", "method: \"patch\""), "Apps Script credential, method, and doPost safety"),
            assert_no_patch_if_match(apps_script_handler_source, "Apps Script Firebase conditional method safety"),
            require_fragment(apps_script_readme_source, "FIREBASE_AUTH_TOKEN", "Apps Script deployment credential documentation"),
            require_fragment(apps_script_readme_source, "exact formatter already used by production", "Apps Script formatter deployment boundary"),
            require_fragment(apps_script_readme_source, "SOLD_FORMATTER_READY", "formatter readiness deployment gate"),
            require_fragment(apps_script_readme_source, "complete-inventory `PUT`", "complete Firebase write documentation"),
            require_fragment(apps_script_readme_source, "three total attempts", "bounded retry documentation"),
        ]),
        ("Special Research options cover save, restore, AI protection, and generated text", lambda: [
            *[
                require_fragment(source, fragment, "Special Research expansion")
                for fragment in (
                    'id="chk_sp_12" value="捷拉奧拉">捷拉奧拉',
                    'id="chk_sp_13" value="色違蒂安希">色違蒂安希',
                    'id="chk_sp_14" value="蒂安希">蒂安希',
                    'id="chk_sp_15" value="色違凱路迪歐">色違凱路迪歐',
                )
            ],
            require_fragment(
                source,
                "for(let i=1; i<=15; i++) newItem['chk_sp_'+i] = getChk('chk_sp_'+i);",
                "Special Research persistence range",
            ),
            require_fragment(
                source,
                "...Array.from({ length: 15 }, (_, index) => `chk_sp_${index + 1}`),",
                "Special Research AI protection range",
            ),
            require_fragment(
                generate_text,
                "for(let i=1; i<=15; i++){ if(checked('chk_sp_'+i)) spList.push(document.getElementById('chk_sp_'+i).value); }",
                "Special Research generated text range",
            ),
            *[
                require_fragment(source, f"'chk_sp_{index}',", "Special Research restoration")
                for index in range(12, 16)
            ],
            require_fragment(
                source,
                ": (txt.includes('蒂安希') && !txt.includes('色違蒂安希'))",
                "Special Research Diancie collision protection",
            ),
            require_fragment(
                source,
                "!txt.includes('凱路迪歐,瑪夏多') &&\n                        !txt.includes('色違凱路迪歐')",
                "Special Research Keldeo collision protection",
            ),
            require_fragment(
                source,
                "setChk('chk_sp_11', item.chk_sp_11 !== undefined ? item.chk_sp_11 : txt.includes('凱路迪歐,瑪夏多'));",
                "Special Research Keldeo and Marshadow restoration",
            ),
        ]),
        ("trainer-team helper loads before the production module", lambda: assert_script_before_module(
            source,
            "trainer-team-helpers.js",
        )),
        ("hundo-count helpers keep exact-parenthesized fallback locked", lambda: [
            assert_snapshot(
                "hundo-count helpers",
                hundo_count_helpers,
                HUNDO_COUNT_HELPERS_HASH,
                HUNDO_COUNT_HELPERS_LENGTH,
            ),
            require_fragment(hundo_count_helpers, "const strictSemanticValid = (", "strict semantic count path"),
            require_fragment(hundo_count_helpers, r"const rawTextContainsSlash = /[\/／]/.test(normalized.raw_count_text);", "raw slash rejection"),
            require_fragment(hundo_count_helpers, "const hasExplicitContextContradiction = (", "explicit context contradiction"),
            require_fragment(hundo_count_helpers, "normalized.active_tab === 'egg'", "egg contradiction"),
            require_fragment(hundo_count_helpers, "normalized.count_source === 'other'", "source contradiction"),
            require_fragment(hundo_count_helpers, "normalized.relative_position === 'other'", "position contradiction"),
            require_fragment(hundo_count_helpers, "const exactParenthesizedTextValid = (", "exact parenthesized fallback"),
            require_fragment(hundo_count_helpers, "const valid = strictSemanticValid || exactParenthesizedTextValid;", "count validation union"),
        ]),
        ("hundo-count schema has the origin/main snapshot", lambda: assert_snapshot(
            "hundo-count schema",
            hundo_count_schema,
            HUNDO_COUNT_SCHEMA_HASH,
            HUNDO_COUNT_SCHEMA_LENGTH,
        )),
        ("hundo-count prompt has the origin/main snapshot", lambda: assert_snapshot(
            "hundo-count prompt",
            hundo_count_prompt,
            HUNDO_COUNT_PROMPT_HASH,
            HUNDO_COUNT_PROMPT_LENGTH,
        )),
        ("whole trainer-team helper has the origin/main snapshot", lambda: assert_snapshot(
            "whole trainer-team helper",
            trainer_helpers_source,
            TRAINER_TEAM_HELPERS_HASH,
            TRAINER_TEAM_HELPERS_LENGTH,
        )),
        ("smart-hundo schema span has the origin/main snapshot", lambda: assert_snapshot(
            "smart-hundo schema span",
            smart_schema,
            SMART_HUNDO_SCHEMA_HASH,
            SMART_HUNDO_SCHEMA_LENGTH,
        )),
        ("ordinary classification prompt retains item and exact-query routing", lambda: assert_snapshot(
            "ordinary classification prompt",
            classification_prompt,
            CLASSIFICATION_PROMPT_HASH,
            CLASSIFICATION_PROMPT_LENGTH,
        )),
        ("ordinary extraction prompt matches focused output contract", lambda: assert_snapshot(
            "ordinary extraction prompt",
            extraction_prompt,
            EXTRACTION_PROMPT_HASH,
            EXTRACTION_PROMPT_LENGTH,
        )),
        ("ordinary resize function has the origin/main snapshot", lambda: assert_snapshot(
            "ordinary resized-image function",
            resized_image_function,
            RESIZED_IMAGE_FUNCTION_HASH,
            RESIZED_IMAGE_FUNCTION_LENGTH,
        )),
        ("Firebase/GAS/manual save path matches reviewed V97 snapshot", lambda: assert_snapshot(
            "Firebase/GAS/manual save path",
            save_account,
            SAVE_ACCOUNT_HASH,
            SAVE_ACCOUNT_LENGTH,
        )),
        ("V97 edit timestamps are isolated from creation and GAS payload", lambda: [
            require_fragment(save_account, "if (hasInventoryFormChanges(existingItem, newItem)) newItem.editedAt = serverTimestamp();", "edit timestamp"),
            require_fragment(save_account, "if (normalizePriceForEdit(existingItem.price) !== normalizePriceForEdit(newItem.price))", "price change condition"),
            require_fragment(save_account, "newItem.priceEditedAt = serverTimestamp();", "price timestamp"),
            require_fragment(save_account, "await update(ref(db, `inventory/${currentEditUid}`), newItem);", "await cloud edit"),
            require_fragment(save_account, 'showMsg("雲端儲存失敗，請重試！", "red");', "failed edit feedback"),
            require_fragment(source, 'timeZone: \'Asia/Taipei\'', "Taiwan display time"),
            *[require_fragment(source, f'<option value="{mode}">', "edit sorting option")
              for mode in ("editedNewest", "editedOldest", "priceEditedNewest", "priceEditedOldest")],
            require_fragment(source, "最後編輯：", "edit time display"),
            require_fragment(source, "最後改價：", "price time display"),
        ]),
        ("newItem literal has the pre-feature snapshot", lambda: assert_snapshot(
            "newItem literal", new_item, NEW_ITEM_HASH, NEW_ITEM_LENGTH
        )),
        ("generateText has the pre-feature snapshot", lambda: assert_snapshot(
            "generateText function", generate_text, GENERATE_TEXT_HASH, GENERATE_TEXT_LENGTH
        )),
        ("ordinary prompt contracts remain explicitly locked", lambda: [
            require_fragment(classification_prompt, "你只能做第一階段分類，禁止抽取數字", "classification prompt"),
            require_fragment(extraction_prompt, "你現在只能做第二階段抽值，禁止重新分類", "extraction prompt"),
            require_fragment(extraction_prompt, "case 'TRAINER_PROFILE_SCREEN':", "profile extraction path"),
            require_fragment(extraction_prompt, "case 'RESOURCE_SCREEN':", "resource extraction path"),
            require_fragment(extraction_prompt, 'item_bag（例如 "391/875"）', "complete item storage pair"),
            require_fragment(extraction_prompt, 'poke_bag="373/1150"', "complete pokemon storage pair"),
            require_fragment(source, "const DEDICATED_VERIFICATION_FIELDS = new Set(['poke_bag', 'item_bag'])", "dedicated storage recovery exclusion"),
            require_fragment(source, "storage_verification_request_count", "storage diagnostics"),
            require_fragment(source, "label: '背包容量驗證'", "storage progress"),
        ]),
        ("trainer-team strict schema and fixed-UI prompt contracts exist", lambda: [
            require_fragment(source, "const TRAINER_TEAM_SCHEMA = {", "trainer-team schema"),
            require_fragment(
                source,
                "name: 'pokemon_go_trainer_team_fixed_ui_extractor'",
                "trainer-team schema name",
            ),
            require_fragment(source, "const buildTrainerTeamPrompt =", "trainer-team prompt"),
            require_fragment(source, "model_team_candidate", "trainer-team model candidate"),
            require_fragment(source, "arrow_or_progress_accent", "trainer-team fixed evidence"),
            require_fragment(source, "yellow UI + blue Dialga", "trainer-team prompt counterexample"),
            require_fragment(source, "red UI + blue/gold Zamazenta", "trainer-team prompt counterexample"),
            require_fragment(source, "body color never overrides fixed UI", "trainer-team prompt authority rule"),
        ]),
        ("trainer-team native PNG and one-request contracts exist", lambda: [
            require_fragment(source, "const buildTrainerTeamEvidenceImage =", "trainer-team evidence image"),
            require_fragment(source, "profile_name_block: { x: 0.02, y: 0.11, width: 0.76, height: 0.22 }", "profile-name crop"),
            require_fragment(source, "level_xp_block: { x: 0, y: 0.55, width: 1, height: 0.34 }", "level/XP crop"),
            require_fragment(source, "canvas.toDataURL('image/png')", "trainer-team lossless PNG"),
            require_fragment(source, "const requestTrainerTeamExtraction =", "trainer-team request"),
            require_fragment(source, "imageDetail: 'high'", "trainer-team high image detail"),
            require_fragment(source, "maxRetries: 1", "trainer-team one-request cap"),
            require_fragment(source, "const runTrainerTeamScan =", "trainer-team per-screenshot scan"),
        ]),
        ("trainer-team ownership stale-write and diagnostics contracts exist", lambda: [
            require_fragment(source, "const beginTrainerTeamScan =", "trainer-team scan ownership"),
            require_fragment(source, "const markTrainerTeamAiValue =", "trainer-team AI ownership"),
            require_fragment(source, "const handleTrainerTeamManualEdit =", "trainer-team manual ownership"),
            require_fragment(source, "const isCurrentTrainerTeamScan =", "trainer-team stale scan guard"),
            require_fragment(source, "const publishTrainerTeamDiagnostics =", "trainer-team diagnostics publisher"),
            require_fragment(source, "const setTrainerTeamStatus =", "trainer-team status writer"),
            require_fragment(source, "window.lastTrainerTeamDiagnostics", "trainer-team public diagnostics"),
            require_fragment(source, "id=\"trainerTeamStatus\"", "trainer-team status UI"),
        ]),
        ("ordinary profile allowed fields are exactly level and XP", lambda: require_fragment(
            source,
            "TRAINER_PROFILE_SCREEN: ['level', 'xp']",
            "ordinary profile allowed fields",
        )),
        ("ordinary profile expected and retry fields are exactly level and XP", lambda: require_occurrences(
            source,
            "TRAINER_PROFILE_SCREEN: ['level', 'xp']",
            3,
            "ordinary profile allowed/expected/retry lists",
        )),
        ("ordinary source priority and autofill give team no authority", lambda: [
            assert_forbidden(
                source_span(
                    source,
                    "        const AI_FIELD_SOURCE_PRIORITY = {",
                    "\n        const AI_FIELD_LABELS =",
                    "ordinary field source priority",
                    include_end=False,
                ),
                ("team: { TRAINER_PROFILE_SCREEN",),
                "ordinary field source priority",
            ),
            assert_forbidden(
                source_span(
                    source,
                    "        const AI_AUTOFILL_FIELD_TO_INPUT = {",
                    "\n        const AI_PROTECTED_INPUT_IDS =",
                    "ordinary autofill mapping",
                    include_end=False,
                ),
                ("team: 'g_team'",),
                "ordinary autofill mapping",
            ),
        ]),
        ("ordinary required-field coverage gives team no authority", lambda: assert_forbidden(
            source_span(
                source,
                "        const AI_REQUIRED_VALIDATION_FIELDS = [",
                "\n        const AI_FIELD_TO_IMAGE_TYPES =",
                "ordinary required-field coverage",
                include_end=False,
            ),
            ("'team'",),
            "ordinary required-field coverage",
        )),
        ("OpenAI endpoint, model, and image-processing settings remain locked", lambda: [
            require_fragment(
                source,
                "const OPENAI_CHAT_COMPLETIONS_URL = 'https://api.openai.com/v1/chat/completions';",
                "OpenAI endpoint",
            ),
            require_fragment(source, "const OPENAI_MODEL = 'gpt-6-luna';", "OpenAI model"),
            require_fragment(source, "const OPENAI_REASONING_EFFORT = 'none';", "Luna reasoning"),
            require_fragment(source, "const HUNDO_COUNT_MODEL = 'gpt-6-luna';", "Hundo count model"),
            require_fragment(source, "const HUNDO_COUNT_REASONING_EFFORT = 'medium';", "Hundo count reasoning"),
            require_fragment(source, "const HUNDO_SMART_MODEL = 'gpt-6.1-sol';", "Smart Hundo model"),
            require_fragment(source, "const HUNDO_SMART_REASONING_EFFORT = 'medium';", "Smart Hundo reasoning"),
            require_fragment(source, "const HUNDO_FORM_VERIFY_MODEL = 'gpt-6.1-sol';", "form verifier model"),
            require_fragment(source, "const HUNDO_FORM_VERIFY_REASONING_EFFORT = 'high';", "form verifier reasoning"),
            require_fragment(source, "const AI_MAX_IMAGE_SIZE = 1000;", "maximum image size"),
            require_fragment(source, "const AI_JPEG_QUALITY = 0.7;", "JPEG quality"),
            require_fragment(source, "const AI_IMAGE_DETAIL = 'auto';", "normal image detail"),
            require_fragment(
                resized_image_function,
                "canvas.toDataURL('image/jpeg', AI_JPEG_QUALITY)",
                "ordinary JPEG conversion",
            ),
        ]),
        ("OpenAI wrapper routes Smart Hundo without an ordinary-model fallback", lambda: [
            require_fragment(openai_request, "const requestModel = options.model || OPENAI_MODEL;", "request model override"),
            require_fragment(openai_request, "requestPayload.reasoning_effort", "Smart Hundo reasoning payload"),
            assert_forbidden(openai_request, ("requestPayload.temperature =",), "unsupported GPT-6 temperature payload"),
            require_fragment(smart_hundo_request, "model: HUNDO_SMART_MODEL", "Smart Hundo model route"),
            require_fragment(smart_hundo_request, "reasoningEffort: HUNDO_SMART_REASONING_EFFORT", "Smart Hundo reasoning route"),
            assert_forbidden(smart_hundo_request, ("OPENAI_MODEL",), "Smart Hundo wrapper fallback"),
        ]),
        ("Smart Hundo prompt delegates recognition safeguards to the shared runtime rules", lambda: [
            require_fragment(source, "【直接視覺辨識原則】", "direct recognition prompt"),
            require_fragment(source, "SmartHundoVisualRules.buildPrimaryVisualRules()", "shared primary prompt builder"),
            require_fragment(visual_rules_source, "visible_label 只能作為次要證據", "secondary label guidance"),
            require_fragment(visual_rules_source, "不得因為 visible_label 只顯示基礎物種，就退回 standard 或 base", "no generic-label fallback"),
            require_fragment(visual_rules_source, "不得被 visible_label 帶回 dialga_standard", "Dialga direct-recognition safeguard"),
            require_fragment(visual_rules_source, "證據不足仍為 uncertain", "insufficient-evidence safeguard"),
        ]),
        ("limited-candidate form verifier request remains isolated and strict", lambda: [
            require_fragment(source, "const HUNDO_FORM_VERIFY_MODEL = 'gpt-6.1-sol';", "verifier model"),
            require_fragment(source, "const HUNDO_FORM_VERIFIER_SCHEMA = {", "verifier schema"),
            require_fragment(
                source,
                "name: 'pokemon_go_smart_hundo_form_verifier_v2'",
                "verifier schema name",
            ),
            require_fragment(source, "const buildSmartHundoFormVerifierPrompt =", "verifier prompt"),
            require_fragment(source, "const requestSmartHundoFormVerification = async", "verifier request"),
            require_fragment(source, "const requestModel = options.model || OPENAI_MODEL;", "optional request model"),
            require_fragment(source, "retryParseErrors === false", "parse retry option"),
            require_fragment(source, "openai_json_parse_error", "parse retry reason code"),
        ]),
        ("API-key settings keep their current and legacy storage keys", lambda: [
            require_fragment(source, "elementId: 'openaiApiKey', storageKey: 'OPENAI_API_KEY'", "API-key setting"),
            require_fragment(source, "legacyStorageKeys: ['geminiApiKey']", "legacy API-key setting"),
            require_fragment(source, "localStorage.setItem(storageKey, input.value.trim())", "settings persistence"),
        ]),
        ("save, GAS, team, resource, and profile paths remain explicit", lambda: [
            require_fragment(save_account, "team: getVal('g_team')", "team save path"),
            require_fragment(save_account, "stardust: getVal('g_stardust'), xp: getVal('g_xp')", "profile save path"),
            require_fragment(save_account, "rarecandy: getVal('st_rarecandy'), coin: getVal('st_coin')", "resource save path"),
            require_fragment(save_account, "update(ref(db, `inventory/${currentEditUid}`), newItem);", "manual update path"),
            require_fragment(save_account, "push(inventoryRef, newItem);", "manual insert path"),
            require_fragment(
                save_account,
                "body: JSON.stringify({ action: 'add', id: sheetId, accountId: accountId, data: decodeURIComponent(newItem.fullText) })",
                "GAS add payload",
            ),
        ]),
        ("generated copywriting paths remain explicit", lambda: [
            require_fragment(generate_text, "res.push(`${lvlStr}${v('g_team')}`);", "team copywriting"),
            require_fragment(generate_text, "res.push(`經驗 ${xpDisplay}`);", "profile copywriting"),
            require_fragment(generate_text, "res.push(`🎒寶可夢背包 ${v('st_poke_bag')}`)", "resource copywriting"),
            require_fragment(
                generate_text,
                "res.push(`✅${v('st_hundo_leg')}隻百神${listStr}`);",
                "hundo copywriting",
            ),
        ]),
        ("autoScan routes hundo screenshots only through smartHundoScan", lambda: (
            require_fragment(auto_scan, "smartHundoScan({", "smart hundo route"),
            assert_forbidden(auto_scan, ("fullHundoScan",), "autoScan"),
        )),
        ("Firebase/GAS save objects exclude V2 state and audit fields", lambda: assert_forbidden_identifiers(
            save_account,
            (
                "purified", "shadow_state", "purified_state",
                "base_species", "form_id", "form_confidence", "form_evidence",
                "effective_form_id", "canonical_official_name",
                "lastSmartHundoDiagnostics", "lastSmartHundoScanResult",
                "lastTrainerTeamDiagnostics", "trainerTeamDiagnostics",
                "fixed_ui_evidence", "model_team_candidate",
                "effective_color", "validation_reasons", "conflicts",
            ),
            "Firebase/GAS save path",
        )),
        ("V2 smart schema contains the strict form and five-dimension card contract", lambda: (
            require_fragment(smart_schema, "name: 'pokemon_go_hundo_smart_extractor_v2'", "V2 smart schema"),
            require_fragment(smart_schema, "rocket_state:", "V2 rocket dimension"),
            require_fragment(smart_schema, "background_type:", "V2 background dimension"),
            assert_hundo_form_schema(smart_schema),
            assert_forbidden_identifiers(
                smart_schema,
                ("hundo_leg", "shadow_state", "purified_state", "global"),
                "V2 smart schema",
            ),
        )),
        ("smart diagnostics and logs exclude sensitive structures", lambda: [
            require_fragment(safe_error_summary, "reasonCode:", "safe error summary"),
            require_fragment(source, "console.warn('Smart hundo operation failed', summary);", "smart warning"),
            *[
                require_fragment(smart_diagnostics_shape, field, "safe smart form diagnostics")
                for field in (
                    "base_species", "raw_form_id", "form_confidence", "form_evidence",
                    "effective_form_id", "canonical_official_name",
                )
            ],
            assert_forbidden_identifiers(
                "\n".join((
                    safe_error_summary,
                    smart_diagnostics_call,
                    smart_diagnostics_shape,
                    console_arguments,
                )),
                (
                    "apiKey", "dataUrl", "originalDataUrl", "classificationDataUrl",
                    "file", "request", "response", "headers", "body", "payload",
                    "authorization", "credentials", "password",
                ),
                "smart diagnostics/log source",
            ),
            assert_forbidden_identifiers(
                console_arguments,
                ("error",),
                "console arguments",
            ),
        ]),
        ("trainer-team diagnostics and logs exclude sensitive structures", lambda: (
            assert_trainer_diagnostics_and_logging_are_safe(source, console_arguments)
        )),
        ("Phase 3 legacy form bridge is removed from production and helpers", lambda: [
            assert_forbidden(source, ("allowLegacyUnstructuredCards",), "production source"),
            assert_forbidden(
                helpers_source,
                ("allowLegacyUnstructuredCards", "legacyOverlapCardSignature", "buildLegacyUnstructuredHundoDisplayName"),
                "smart hundo helper",
            ),
        ]),
        ("manual V2 acceptance document preserves pipeline cases", assert_manual_v2_acceptance_doc),
        ("manual V1 form acceptance document has pending real-image cases", assert_manual_v1_form_acceptance_doc),
        ("Task 7 safe diagnostics and status remain allowlisted", lambda: assert_task7_safe_diagnostics_and_status(source, helpers_source)),
        ("form verifier manual acceptance document is private and pending", assert_form_verifier_manual_acceptance_doc),
    ])

    failures: list[str] = []
    for label, check in checks:
        try:
            check()
        except AssertionError as error:
            failures.append(f"FAIL: {label}\n  {error}")
        else:
            print(f"PASS: {label}")

    # Every GAS JSON object is deliberately small and shallow. Verify none can
    # serialize the in-memory smart-audit state or a per-card purified flag.
    gas_objects = re.findall(r"body:\s*JSON\.stringify\((\{[^{}]*\})\)", source, flags=re.DOTALL)
    if not gas_objects:
        failures.append("FAIL: GAS payload audit\n  no JSON.stringify object payloads were found")
    else:
        forbidden = (
            "purified", "shadow_state", "purified_state",
            "base_species", "form_id", "form_confidence", "form_evidence",
            "effective_form_id", "canonical_official_name",
            "lastSmartHundoDiagnostics", "lastSmartHundoScanResult",
            "lastTrainerTeamDiagnostics", "trainerTeamDiagnostics",
            "fixed_ui_evidence", "model_team_candidate",
            "effective_color", "validation_reasons", "conflicts",
        )
        leaking = [payload for payload in gas_objects if any(term in payload for term in forbidden)]
        if leaking:
            failures.append("FAIL: GAS payload audit\n  a GAS payload contains a forbidden audit/card field")
        else:
            print("PASS: GAS JSON payloads exclude smart audit and purified fields")

    blocked: list[str] = []
    node_executable = shutil.which("node")
    node_tests = (
        ("focused scan integration tests", ROOT / "tests" / "ai-scan-focused.test.js"),
        ("storage verification tests", ROOT / "tests" / "storage-capacity-recognition.test.js"),
        ("shiny legendary count tests", ROOT / "tests" / "shiny-legendary-count.test.js"),
        ("item tile count tests", ROOT / "tests" / "item-masterball-rarecandy-recognition.test.js"),
        ("scan request budget tests", ROOT / "tests" / "ai-scan-pipeline.test.js"),
        ("scan diagnostics tests", ROOT / "tests" / "ai-scan-diagnostics.test.js"),
        ("Smart Hundo scan priority tests", ROOT / "tests" / "smart-hundo-priority-scan.test.js"),
        ("Smart Hundo assembled runtime prompt tests", ROOT / "tests" / "smart-hundo-visual-rules.test.js"),
        ("position-first deterministic tests", ROOT / "tests" / "smart-hundo-position-first.test.js"),
        ("sold-account cleanup tests", SOLD_CLEANUP_TEST),
        ("Apps Script SOLD reconciliation tests", ROOT / "tests" / "apps-script-sold-reconcile.test.js"),
    )
    if node_executable is None:
        blocked.extend(label for label, _path in node_tests)
    else:
        for label, test_path in node_tests:
            completed = subprocess.run(
                [node_executable, str(test_path)],
                cwd=ROOT, capture_output=True, text=True, check=False
            )
            if completed.returncode != 0:
                failures.append(f"FAIL: {label}\n  {completed.stdout}{completed.stderr}")
            else:
                print(completed.stdout.strip())

    if node_executable is None:
        blocked.append("V97 inventory edit sorting tests")
    else:
        edit_tests = subprocess.run(
            [node_executable, "-e", r"""const assert = require('node:assert/strict');
const fs = require('node:fs');
const source = fs.readFileSync('index.html', 'utf8');
const start = source.indexOf('        const normalizeTimestamp =');
const end = source.indexOf("        window.addEventListener('DOMContentLoaded'", start);
assert.ok(start >= 0 && end > start);
const h = new Function(source.slice(start, end) + ';return {sortInventoryData,formatInventoryEditTime,hasInventoryFormChanges};')();
const a = {timestamp:3, editedAt:100, price:'200'};
const b = {timestamp:2, editedAt:200, priceEditedAt:300, price:'100'};
const c = {timestamp:1, price:'300'};
const items = [a,b,c];
assert.deepEqual(h.sortInventoryData(items,'active','editedNewest'),[b,a,c]);
assert.deepEqual(h.sortInventoryData(items,'active','editedOldest'),[c,a,b]);
assert.deepEqual(h.sortInventoryData(items,'active','priceEditedNewest'),[b,a,c]);
assert.deepEqual(h.sortInventoryData(items,'active','priceEditedOldest'),[a,c,b]);
assert.deepEqual(h.sortInventoryData(items,'active','newest'),[a,b,c]);
assert.deepEqual(h.sortInventoryData(items,'active','priceDesc'),[c,a,b]);
assert.equal(h.formatInventoryEditTime(0),'無紀錄');
assert.equal(h.formatInventoryEditTime(Date.UTC(2026,11,25,2,33,0)),'2026/12/25 10:33:00');
assert.equal(h.hasInventoryFormChanges({price:'100'},{price:'100'}),false);
assert.equal(h.hasInventoryFormChanges({price:'100'},{price:'200'}),true);
assert.equal(h.hasInventoryFormChanges({price:'100',level:'20'},{price:'100',level:'21'}),true);
console.log('PASS V97 edit sorting, price sorting, Taiwan time, and form change detection');"""],
            cwd=ROOT, capture_output=True, text=True, check=False
        )
        if edit_tests.returncode != 0:
            failures.append(f"FAIL: V97 inventory edit sorting tests\n  {edit_tests.stdout}{edit_tests.stderr}")
        else:
            print(edit_tests.stdout.strip())

    if failures:
        print("\n".join(failures), file=sys.stderr)
        return 1
    if blocked:
        for label in blocked:
            print(f"BLOCKED: {label} (Node.js executable is unavailable)")
        print(f"Static source regression checks passed: {len(checks) + 1}")
        return 2
    print(f"Source regression checks passed: {len(checks) + 1}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
