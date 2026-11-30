import generation
import retrieval


def _chunk(text, source, score=1.0, doc_type="pdf"):
    return {
        "text": text,
        "source_file": source,
        "doc_type": doc_type,
        "distance": 1.0 - score,
        "hybrid_score": score,
    }


def test_low_value_filter_rejects_manual_fragments_but_keeps_structured_facts():
    assert retrieval._is_low_value_chunk("No.", {"doc_type": "pdf"})
    assert retrieval._is_low_value_chunk(
        "RF PATH AND CONTROL PATH OF 3D ASR UNCLASSIFIED 12",
        {"doc_type": "pptx"},
    )
    assert not retrieval._is_low_value_chunk(
        "band: C/D Band",
        {"doc_type": "system_specifications"},
    )


def test_source_paths_are_normalized_to_portable_dataset_paths():
    source = (
        r"C:\old-machine\3d_asr_agent_rag\Processed_Dataset"
        r"\PCR\data.json"
    )

    assert retrieval._canonical_source_file(source, {"subsystem": "PCR"}) == "PCR/data.json"


def test_named_subsystem_does_not_match_a_different_tagged_subsystem():
    ups_chunk = (
        "Subsystem: UPS. It supplies backup power to critical components "
        "including CPR and PCR."
    )

    assert not retrieval._chunk_mentions_subsystem(
        ups_chunk,
        {"subsystem": "UPS"},
        "CPR",
    )
    assert retrieval._chunk_mentions_subsystem(
        "Cleaning procedure for the CPR rack.",
        {"subsystem": "CPR"},
        "CPR",
    )


def test_content_deduplication_removes_cross_source_near_duplicates():
    first = _chunk(
        "Process and Control Rack preventive maintenance procedure includes "
        "cleaning the rack blowers filters and checking all connectors safely.",
        "manual-a.pdf",
    )
    duplicate = _chunk(
        "Process and Control Rack preventive maintenance procedure includes "
        "cleaning the rack blowers filters and checking all connectors safely.",
        "manual-b.pdf",
        score=0.9,
    )

    result = retrieval._deduplicate_and_diversify([first, duplicate])

    assert result == [first]


def test_procedure_detection_does_not_expand_definition_or_purpose_questions():
    assert retrieval._is_procedure_query("How to clean the PCR air filters?")
    assert retrieval._is_procedure_query("Procedure for replacing the RF Variac")
    assert not retrieval._is_procedure_query("What is the purpose of the interlock key?")
    assert not retrieval._is_procedure_query("What is EMCU?")


def test_safety_evidence_is_reserved_in_final_context():
    general = [
        _chunk(f"PCR maintenance evidence {index}", f"manual-{index}.pdf", 1 - index / 100)
        for index in range(8)
    ]
    safety = [
        _chunk("Switch off power before servicing.", "safety.json", 0.5, "safety"),
        _chunk("Verify zero voltage before opening.", "safety.json", 0.4, "safety"),
    ]

    selected = retrieval._ensure_doc_type(
        general + safety,
        general,
        "safety",
        minimum=2,
    )

    assert len(selected) == retrieval.MAX_FINAL
    assert sum(chunk["doc_type"] == "safety" for chunk in selected) == 2


def test_power_flow_reserves_structured_pau_ups_and_edr_records():
    general = [
        _chunk(f"General power evidence {index}", f"manual-{index}.pdf", 1 - index / 100)
        for index in range(8)
    ]
    structured = []
    for subsystem in ("PAU", "UPS", "EDR"):
        item = _chunk(
            f"description: Authoritative {subsystem} power relationship",
            f"{subsystem}/data.json",
            0.5,
            "subsystem_data",
        )
        item["subsystem"] = subsystem
        structured.append(item)

    selected = retrieval._ensure_subsystem_descriptions(
        general + structured,
        general,
        ("PAU", "UPS", "EDR"),
    )

    assert len(selected) == retrieval.MAX_FINAL
    assert {
        chunk.get("subsystem")
        for chunk in selected
        if chunk.get("doc_type") == "subsystem_data"
    } == {"PAU", "UPS", "EDR"}


def test_non_latin_script_detection_uses_real_unicode_ranges():
    assert generation._has_script_corruption("यह उत्तर देवनागरी में है")
    assert generation._has_script_corruption("Ответ на русском")
    assert not generation._has_script_corruption("Romanized Hindi answer with PCR")


def test_numeric_grounding_flags_only_values_missing_from_evidence():
    chunks = [{
        "text": "The UPS provides backup for 10 minutes at 7 kVA.",
    }]

    assert generation._unsupported_numeric_claims(
        "Backup is 10 minutes at 7 kVA.",
        chunks,
    ) == []
    assert generation._unsupported_numeric_claims(
        "Backup is 30 minutes at 7 kVA.",
        chunks,
    ) == ["30minutes"]


def test_wrong_known_acronym_expansions_are_rejected():
    assert generation._unsupported_acronym_expansions(
        "CPR (Constant False Alarm Rate Processor) feeds TCU (Transmit Control Unit)."
    ) == [
        "CPR (Constant False Alarm Rate Processor)",
        "TCU (Transmit Control Unit)",
    ]
    assert generation._unsupported_acronym_expansions(
        "CPR (Central Processing Rack) communicates with TCU (Turning Control Unit)."
    ) == []


def test_complete_power_flow_requires_all_supported_path_entities():
    chunks = [{
        "text": "Ship supply is adapted by PAU, backed by UPS, and distributed through EDR.",
    }]

    assert generation._missing_required_entities(
        "Explain the complete power flow from ship supply to radar subsystems.",
        "Ship supply passes through the PAU and EDR.",
        chunks,
    ) == ["UPS"]
    assert generation._missing_required_entities(
        "Explain the complete power flow from ship supply to radar subsystems.",
        "Ship supply passes through PAU and UPS paths into EDR.",
        chunks,
    ) == []


def test_sanitizer_removes_retrieval_meta_commentary():
    assert generation._sanitize_response(
        "The UPS backup is 10 minutes.\n"
        "These steps are directly supported by the provided evidence."
    ) == "The UPS backup is 10 minutes."


def test_generation_prompt_contains_subsystem_and_grounding_controls():
    prompt = generation.build_prompt(
        "What is the CPR output?",
        [{
            "text": "output: 230 VAC",
            "source_file": "CPR/data.json",
            "doc_type": "subsystem_data",
            "subsystem": "CPR",
            "unit_type": "specification",
            "unit_number": "CPR",
        }],
    )

    assert "Never merge similar-looking procedures from different subsystems" in prompt
    assert "subsystem=CPR" in prompt
    assert "output: 230 VAC" in prompt
