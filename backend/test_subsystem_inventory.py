import subsystem_walkthrough


def test_canonical_inventory_has_all_documented_subsystems():
    subsystems = subsystem_walkthrough.list_subsystems()

    assert [item["code"] for item in subsystems] == [
        "AAG", "ADPG", "CPR", "DAVC", "EC", "EDR",
        "EMCU", "PAU", "PCR", "TCU", "UPS",
    ]


def test_inventory_question_variants_are_matched():
    questions = [
        "how many total subsystems we have",
        "how many subsystems are there in radar",
        "subsystems in radar",
        "whatare the susbystems there in radar",
        "list all radar subsystems",
        "name the subsystems of the 3D ASR",
    ]

    assert all(
        subsystem_walkthrough.is_inventory_question(question)
        for question in questions
    )


def test_specific_subsystem_questions_still_use_rag():
    questions = [
        "Which radar subsystems receive power from the UPS?",
        "What are the main above-deck and below-deck subsystems?",
        "Compare the functions of the radar subsystems.",
        "Where are the radar subsystems located?",
    ]

    assert not any(
        subsystem_walkthrough.is_inventory_question(question)
        for question in questions
    )


def test_inventory_answer_is_derived_from_loaded_records():
    answer = subsystem_walkthrough.subsystem_inventory_answer("en")

    assert "11 documented major subsystems" in answer
    for item in subsystem_walkthrough.list_subsystems():
        assert item["code"] in answer
        assert item["full_name"] in answer


def test_power_flow_intent_variants_are_structured_not_exact_string_matches():
    questions = [
        "Explain the complete power flow from ship supply to radar subsystems",
        "Describe the 3D ASR power distribution path",
        "How does ship power reach the radar subsystems?",
        "Show the radar power supply flow from the ship",
    ]

    assert all(
        subsystem_walkthrough.is_power_flow_question(question)
        for question in questions
    )
    assert not subsystem_walkthrough.is_power_flow_question(
        "Which radar subsystems receive power from the UPS?"
    )


def test_power_flow_answer_is_derived_from_pau_ups_and_edr_records():
    answer = subsystem_walkthrough.power_flow_answer("en")

    assert "PAU-I provides 400 VAC, 3-Phase, 50 Hz, 40 kVA" in answer
    assert "PAU-II provides 440 VAC, 3-Phase, 50 Hz, 20 kVA" in answer
    assert "UPS: 230 VAC, 1-Phase" in answer
    assert "EDR" in answer
    assert "CPR, PCR and EC" in answer


def test_direct_subsystem_overview_questions_are_matched():
    cases = {
        "EDR": "EDR",
        "tell me about edr": "EDR",
        "tell me abput EDR": "EDR",
        "WHAT IS PCR": "PCR",
        "what does CPR do": "CPR",
    }
    assert {
        question: subsystem_walkthrough.match_overview_question(question)
        for question in cases
    } == cases


def test_detailed_subsystem_questions_still_use_rag():
    assert subsystem_walkthrough.match_overview_question(
        "What LEDs and displays are present on the EDR and what are they used for?"
    ) is None


def test_subsystem_overview_uses_authoritative_description():
    answer = subsystem_walkthrough.subsystem_overview_answer("PCR", "en")
    assert answer.startswith("PCR - Process and Control Rack:")
    assert "signal generation, reception, and initial signal processing" in answer
