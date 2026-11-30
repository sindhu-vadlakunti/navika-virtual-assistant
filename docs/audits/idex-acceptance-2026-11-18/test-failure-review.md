# Backend and browser test failure review

## Interpretation

The initial run is preserved in full. Missing fixture data and obsolete test harnesses are not counted as confirmed live product failures. Corrected targeted rechecks are recorded separately; no source fixes were made.

| Run | Function nodes | Failed functions | Failure events |
|---|---:|---:|---:|
| full | 676 | 40 | 136 |
| corrected_routing_visual | 43 | 5 | 94 |
| isolated_recovery | 4 | 4 | 4 |

The initial pytest summary reports 640 passed, 136 failed and 157 subtests passed. A unittest function can emit many failure nodes, so these numbers are not distinct product defects. The XML suite test-count includes subtest accounting; use the per-suite/function/event table for interpretation.

## Triage

- **Confirmed deterministic routing defect:** 92 catalogue-routing failure events plus two safety-routing failures persist in the corrected fixture and direct current-catalogue reproduction. Informational fault names are treated as work/repair intent.
- **Corrected audit fixture:** root parts.json was omitted from the initial disposable legacy root. After adding it, all 20 visual-guide safety/diagnostics/service functions pass. Do not treat the initial 15 visual failure events as live mapping defects.
- **Obsolete AST harnesses:** Request/runtime_security/threading and other current dependencies are absent from several extracted-route namespaces. NameError setup failures and several HTTP 500s therefore cannot establish production authorization failures. The real signed-in/unauthorized/logout boundaries were separately verified.
- **Documents browser fixture:** its mocked /documents response does not populate the current combined-library path. Live authenticated page and all document links pass. Repair the fixture contract.
- **Recovery/contract discrepancies:** all four targeted root/image/history checks fail independently. Investigate intended behavior versus current expectations. This review does not assert live data loss or a remotely exploitable path from those failures.
- **TTS cache test:** compares two ScopedPath wrapper objects; live EN/HI synthesis succeeds. Check resolved cache paths/semantic equality before attributing this to audio-cache behavior.

## Per-suite results

| Run | Suite | Functions | Failed functions | Failure events |
|---|---|---:|---:|---:|
| full | test_admin_user_update | 7 | 7 | 7 |
| full | test_assistant_resources | 25 | 0 | 0 |
| full | test_conversations | 25 | 0 | 0 |
| full | test_deployment_audit | 6 | 0 | 0 |
| full | test_developer_time_login | 7 | 0 | 0 |
| full | test_device_trust | 16 | 0 | 0 |
| full | test_documents_library | 4 | 0 | 0 |
| full | test_fault_catalog_routing | 3 | 3 | 92 |
| full | test_fault_router | 1 | 0 | 0 |
| full | test_headset_access | 4 | 0 | 0 |
| full | test_imports | 59 | 0 | 0 |
| full | test_instructional_wording | 6 | 0 | 0 |
| full | test_language_detect | 8 | 0 | 0 |
| full | test_library_index | 4 | 0 | 0 |
| full | test_logbook | 10 | 0 | 0 |
| full | test_maintenance_schedule | 7 | 0 | 0 |
| full | test_parts_catalog | 7 | 0 | 0 |
| full | test_phase1_remediation | 40 | 1 | 1 |
| full | test_phase1_security | 30 | 1 | 1 |
| full | test_phase2_platform | 50 | 3 | 3 |
| full | test_phase2_remediation | 27 | 2 | 2 |
| full | test_phase3_remediation | 72 | 0 | 0 |
| full | test_quest_capture | 7 | 0 | 0 |
| full | test_quest_gateway | 5 | 0 | 0 |
| full | test_reference_pictures | 4 | 4 | 4 |
| full | test_retrieval_quality | 13 | 0 | 0 |
| full | test_safety_routing | 20 | 2 | 2 |
| full | test_ship_management | 52 | 0 | 0 |
| full | test_spare_parts_catalog | 3 | 0 | 0 |
| full | test_spares_stock | 8 | 3 | 3 |
| full | test_stt_module | 6 | 0 | 0 |
| full | test_subsystem_detail_api | 8 | 0 | 0 |
| full | test_subsystem_inventory | 9 | 0 | 0 |
| full | test_subsystem_inventory_retrieval | 2 | 0 | 0 |
| full | test_superadmin_console | 8 | 5 | 5 |
| full | test_text_cleanup | 4 | 0 | 0 |
| full | test_tts_module | 16 | 1 | 1 |
| full | test_usb_bridge | 4 | 0 | 0 |
| full | test_validation_service | 7 | 0 | 0 |
| full | test_video_library | 27 | 0 | 0 |
| full | test_visual_guide_animation_safety | 4 | 2 | 9 |
| full | test_visual_guide_app | 9 | 0 | 0 |
| full | test_visual_guide_audio | 3 | 0 | 0 |
| full | test_visual_guide_diagnostics | 5 | 3 | 3 |
| full | test_visual_guide_service | 11 | 3 | 3 |
| full | test_visual_transport | 13 | 0 | 0 |
| full | test_work_answer | 10 | 0 | 0 |
| corrected_routing_visual | test_fault_catalog_routing | 3 | 3 | 92 |
| corrected_routing_visual | test_safety_routing | 20 | 2 | 2 |
| corrected_routing_visual | test_visual_guide_animation_safety | 4 | 0 | 0 |
| corrected_routing_visual | test_visual_guide_diagnostics | 5 | 0 | 0 |
| corrected_routing_visual | test_visual_guide_service | 11 | 0 | 0 |
| isolated_recovery | test_phase2_platform | 2 | 2 | 2 |
| isolated_recovery | test_phase2_remediation | 2 | 2 | 2 |

## Failing functions and representative messages

### full

- `test_admin_user_update::test_accounts_without_users_manage_cannot_edit` — 1 event(s). NameError: name 'Request' is not defined
- `test_admin_user_update::test_admin_edits_name_permissions_and_password` — 1 event(s). NameError: name 'Request' is not defined
- `test_admin_user_update::test_administrator_accounts_are_protected` — 1 event(s). NameError: name 'Request' is not defined
- `test_admin_user_update::test_blank_password_keeps_the_current_one` — 1 event(s). NameError: name 'Request' is not defined
- `test_admin_user_update::test_only_an_administrator_grants_the_administrator_role` — 1 event(s). NameError: name 'Request' is not defined
- `test_admin_user_update::test_short_password_is_refused` — 1 event(s). NameError: name 'Request' is not defined
- `test_admin_user_update::test_unknown_account` — 1 event(s). NameError: name 'Request' is not defined
- `test_fault_catalog_routing::test_every_fault_name_has_clear_corrective_and_information_routes` — 77 event(s). AssertionError: {'matched': True, 'fault_id': 'fault_001', 'fault_name': 'FSU Global Failure', 'fixed_answer': 'FSU Global Failure:\nSTEP 1. Begin by inspecting the SCG / PCR cabinet.\nSTEP 2. Next, remove the ECBU (Equipment Control and BITE Unit), LOSU (Local Oscillator Unit), and Frequency Synthesizer Unit. Clean each unit with a lint-free cloth, then re-insert it.\nSTEP 3. 
- `test_fault_catalog_routing::test_every_generated_acronym_task_alias_routes_without_templates` — 7 event(s). AssertionError: {'matched': True, 'fault_id': 'aag_002', 'fault_name': 'Tx Power Supply (TXPS) Replacement', 'fixed_answer': 'Tx Power Supply (TXPS) Replacement [Antenna Array Group (Active Antenna Group)]:\nSTEP 1. First, go to the Operator Room and find the Console.\nSTEP 2. Next, stop the turn of the Antenna.\nSTEP 3. Next, go to the Equipment Room and find the TCU.\nSTEP 4.
- `test_fault_catalog_routing::test_maintenance_task_nouns_are_globally_corrective` — 8 event(s). AssertionError: 'corrective' != 'informational' - corrective + informational
- `test_phase1_remediation::test_unity_registration_event_delivery_and_revocation` — 1 event(s). NameError: name 'Request' is not defined
- `test_phase1_security::test_all_production_http_operations_are_guarded_before_validation` — 1 event(s). NameError: name 'threading' is not defined. Did you forget to import 'threading'?
- `test_phase2_platform::test_bad_root_and_immutable_defaults` — 1 event(s). Failed: DID NOT RAISE ValueError
- `test_phase2_platform::test_managed_http_authentication_and_protected_media` — 1 event(s). NameError: name 'Request' is not defined
- `test_phase2_platform::test_approved_guide_audio_and_pictures_survive_new_deployment` — 1 event(s). AssertionError: assert False + where False = exists() + where exists = (WindowsPath('C:/Users/tharu/AppData/Local/Temp/pytest-of-tharu/pytest-0/test_approved_guide_audio_and_0/managed/ships/173bc2d0-42bc-4526-a798-e51b13029f51/images') / 'Processed_Dataset/3d asr images/3d asr images/images/Guide_images/manual.png').exists + where WindowsPath('C:/Users/tharu/AppData/Local/Temp/
- `test_phase2_remediation::test_company_conversations_survive_migration_reset_and_rollback` — 1 event(s). KeyError: 'Conversation not found'
- `test_phase2_remediation::test_company_history_http_after_reset` — 1 event(s). IndexError: list index out of range
- `test_reference_pictures::test_a_new_manual_or_topic_is_created_and_reused_by_name` — 1 event(s). NameError: name 'Request' is not defined
- `test_reference_pictures::test_bad_files_names_and_folders_are_rejected_before_anything_is_written` — 1 event(s). NameError: name 'Request' is not defined
- `test_reference_pictures::test_only_administrators_can_add_pictures` — 1 event(s). NameError: name 'Request' is not defined
- `test_reference_pictures::test_pictures_are_added_to_a_manual_with_their_names` — 1 event(s). NameError: name 'Request' is not defined
- `test_safety_routing::test_information_question_about_exact_fault_goes_to_rag` — 1 event(s). AssertionError: {'matched': True, 'fault_id': 'fault_001', 'fault_name': 'FSU Global Failure', 'fixed_answer': 'FSU Global Failure:\nSTEP 1. Begin by inspecting the SCG / PCR cabinet.\nSTEP 2. Next, remove the ECBU (Equipment Control and BITE Unit), LOSU (Local Oscillator Unit), and Frequency Synthesizer Unit. Clean each unit with a lint-free cloth, then re-insert it.\nSTEP 3. 
- `test_safety_routing::test_information_request_for_abbreviated_task_still_goes_to_rag` — 1 event(s). AssertionError: {'matched': True, 'fault_id': 'aag_002', 'fault_name': 'Tx Power Supply (TXPS) Replacement', 'fixed_answer': 'Tx Power Supply (TXPS) Replacement [Antenna Array Group (Active Antenna Group)]:\nSTEP 1. First, go to the Operator Room and find the Console.\nSTEP 2. Next, stop the turn of the Antenna.\nSTEP 3. Next, go to the Equipment Room and find the TCU.\nSTEP 4.
- `test_spares_stock::test_everyone_signed_in_can_read_stock_and_history` — 1 event(s). NameError: name 'Request' is not defined
- `test_spares_stock::test_logbook_changes_reach_stock_through_the_api` — 1 event(s). NameError: name 'Request' is not defined
- `test_spares_stock::test_only_administrators_change_stock` — 1 event(s). NameError: name 'Request' is not defined
- `test_superadmin_console::test_last_administrator_cannot_be_removed_or_demoted` — 1 event(s). json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)
- `test_superadmin_console::test_logo_over_two_megabytes_is_refused_and_a_small_one_saved` — 1 event(s). AssertionError: 500 != 400
- `test_superadmin_console::test_only_the_superadmin_uses_the_superadmin_editor` — 1 event(s). AssertionError: 500 != 403
- `test_superadmin_console::test_password_reset_needs_eight_characters_and_blank_keeps_it` — 1 event(s). json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)
- `test_superadmin_console::test_technicians_can_still_be_removed` — 1 event(s). json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)
- `test_tts_module::test_hindi_and_hinglish_share_kokoro_cache` — 1 event(s). AssertionError: ScopedPath('tts_cache') != ScopedPath('tts_cache')
- `test_visual_guide_animation_safety::test_fault_context_parts_keep_highlight_without_animation` — 8 event(s). AssertionError: '' != 'RXU' + RXU
- `test_visual_guide_animation_safety::test_fsu_named_parts_still_animate` — 1 event(s). AssertionError: Lists differ: [('', '', 'none'), ('', '', 'none'), ('', '', 'none')] != [('SCG', '', 'machine_part'), ('ECBU', 'remo[38 chars]ll')] First differing element 0: ('', '', 'none') ('SCG', '', 'machine_part') - [('', '', 'none'), ('', '', 'none'), ('', '', 'none')] + [('SCG', '', 'machine_part'), + ('ECBU', 'remove', 'full'), + ('ECBU', 'reinsert', 'full')]
- `test_visual_guide_diagnostics::test_fixed_fault_logs_one_identity_line_per_step_with_catalog` — 1 event(s). AssertionError: Regex didn't match: '^[0-9a-f]{12}$' not found in 'missing'
- `test_visual_guide_diagnostics::test_identified_assistant_guide_logs_no_warning` — 1 event(s). AssertionError: Unexpected logs found: ["WARNING:visual_guide_service:Visual Guide step without identity: session_id=visual-guide-dd078d0ee0684268a53923c63bc46805 guide_id=vg_assistant_2ba89997fc844cd2b4a0e5bee19d7bc0 mode=assistant_instruction step=1/2 instruction='Wait for five minutes.'", "WARNING:visual_guide_service:Visual Guide step without identity: session_id=visual-gui
- `test_visual_guide_diagnostics::test_logging_does_not_change_the_step_payload` — 1 event(s). AssertionError: Tuples differ: ('', '', '', 'none') != ('PCR', 'SCG', '', 'machine_part') First differing element 0: '' 'PCR' - ('', '', '', 'none') + ('PCR', 'SCG', '', 'machine_part')
- `test_visual_guide_service::test_fixed_fault_catalog_parses_uppercase_dot_steps` — 1 event(s). AssertionError: '' != 'PCR' + PCR
- `test_visual_guide_service::test_selected_assistant_steps_highlight_named_parts_without_animation` — 1 event(s). AssertionError: Tuples differ: ('', '', '') != ('PCR', 'SCG', '') First differing element 0: '' 'PCR' - ('', '', '') + ('PCR', 'SCG', '') ? +++ +++
- `test_visual_guide_service::test_start_queues_only_first_step` — 1 event(s). AssertionError: '' != 'PCR' + PCR

### corrected_routing_visual

- `test_fault_catalog_routing::test_every_fault_name_has_clear_corrective_and_information_routes` — 77 event(s). AssertionError: {'matched': True, 'fault_id': 'fault_001', 'fault_name': 'FSU Global Failure', 'fixed_answer': 'FSU Global Failure:\nSTEP 1. Begin by inspecting the SCG / PCR cabinet.\nSTEP 2. Next, remove the ECBU (Equipment Control and BITE Unit), LOSU (Local Oscillator Unit), and Frequency Synthesizer Unit. Clean each unit with a lint-free cloth, then re-insert it.\nSTEP 3. 
- `test_fault_catalog_routing::test_every_generated_acronym_task_alias_routes_without_templates` — 7 event(s). AssertionError: {'matched': True, 'fault_id': 'aag_002', 'fault_name': 'Tx Power Supply (TXPS) Replacement', 'fixed_answer': 'Tx Power Supply (TXPS) Replacement [Antenna Array Group (Active Antenna Group)]:\nSTEP 1. First, go to the Operator Room and find the Console.\nSTEP 2. Next, stop the turn of the Antenna.\nSTEP 3. Next, go to the Equipment Room and find the TCU.\nSTEP 4.
- `test_fault_catalog_routing::test_maintenance_task_nouns_are_globally_corrective` — 8 event(s). AssertionError: 'corrective' != 'informational' - corrective + informational
- `test_safety_routing::test_information_question_about_exact_fault_goes_to_rag` — 1 event(s). AssertionError: {'matched': True, 'fault_id': 'fault_001', 'fault_name': 'FSU Global Failure', 'fixed_answer': 'FSU Global Failure:\nSTEP 1. Begin by inspecting the SCG / PCR cabinet.\nSTEP 2. Next, remove the ECBU (Equipment Control and BITE Unit), LOSU (Local Oscillator Unit), and Frequency Synthesizer Unit. Clean each unit with a lint-free cloth, then re-insert it.\nSTEP 3. 
- `test_safety_routing::test_information_request_for_abbreviated_task_still_goes_to_rag` — 1 event(s). AssertionError: {'matched': True, 'fault_id': 'aag_002', 'fault_name': 'Tx Power Supply (TXPS) Replacement', 'fixed_answer': 'Tx Power Supply (TXPS) Replacement [Antenna Array Group (Active Antenna Group)]:\nSTEP 1. First, go to the Operator Room and find the Console.\nSTEP 2. Next, stop the turn of the Antenna.\nSTEP 3. Next, go to the Equipment Room and find the TCU.\nSTEP 4.

### isolated_recovery

- `test_phase2_platform::test_bad_root_and_immutable_defaults` — 1 event(s). Failed: DID NOT RAISE ValueError
- `test_phase2_platform::test_approved_guide_audio_and_pictures_survive_new_deployment` — 1 event(s). AssertionError: assert False + where False = exists() + where exists = (WindowsPath('C:/Users/tharu/AppData/Local/Temp/pytest-of-tharu/pytest-1/test_approved_guide_audio_and_0/managed/ships/e1d56e62-1386-4cc9-b53b-4ca0d3af9142/images') / 'Processed_Dataset/3d asr images/3d asr images/images/Guide_images/manual.png').exists + where WindowsPath('C:/Users/tharu/AppData/Local/Temp/
- `test_phase2_remediation::test_company_conversations_survive_migration_reset_and_rollback` — 1 event(s). KeyError: 'Conversation not found'
- `test_phase2_remediation::test_company_history_http_after_reset` — 1 event(s). IndexError: list index out of range

