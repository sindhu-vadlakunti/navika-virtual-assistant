from retrieval import _build_subsystem_inventory_chunk, _is_subsystem_inventory_query


def test_inventory_query_detection():
    assert _is_subsystem_inventory_query("How many subsystems are there in radar?")
    assert _is_subsystem_inventory_query("List all radar subsystems")
    assert not _is_subsystem_inventory_query("What is the function of PCR?")


def test_inventory_groups_pau_variants_into_one_subsystem():
    docs = [
        "subsystems #1:\n  subsystem: AAG\n  full_name: Active Antenna Group",
        "subsystems #2:\n  subsystem: PAU-I\n  full_name: Power Adaptation Unit Type-I",
        "subsystems #3:\n  subsystem: PAU-II\n  full_name: Power Adaptation Unit Type-II",
    ]
    metas = [{"source_file": "system_specifications.json"}] * 3
    result = _build_subsystem_inventory_chunk(docs, metas)
    assert "2 logical subsystems" in result["text"]
    assert "PAU-I" in result["text"] and "PAU-II" in result["text"]
