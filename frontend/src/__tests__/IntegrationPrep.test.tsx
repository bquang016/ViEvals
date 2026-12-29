import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { apiClient } from "../api/client";
import { IntegrationPrepPanel } from "../components/datasets/IntegrationPrepPanel";
import { ToastProvider } from "../components/ui";

vi.mock("../api/client", () => ({
  apiClient: {
    GET: vi.fn(),
    POST: vi.fn(),
  },
  normalizeApiError: (e: unknown) => ({
    code: "ERR",
    message: e instanceof Error ? e.message : String(e),
  }),
}));

describe("IntegrationPrepPanel (Phase 4.0 No-code First UI)", () => {
  it("loads synthetic FoodGo bundle, lists multi-sheet options, previews compilation & zero-network dry payload", async () => {
    const getMock = vi.mocked(apiClient.GET);
    const postMock = vi.mocked(apiClient.POST);

    getMock.mockImplementation((async (url: string) => {
      if (url === "/api/v1/integration-prep/templates") {
        return {
          data: {
            foodgo_synthetic_bundle: {
              target_id: "synthetic_foodgo_mock",
              profile: {
                profile_key: "company_qa_six_field_v1",
                name: "QA 6-Field",
                version_number: 1,
                session_boundary_policy: {
                  mode: "marker_in_column",
                  reset_markers: ["$RESET"],
                  metadata_ref_prefixes: ["_USER_METADATA_"],
                  missing_initial_boundary_policy: "require_explicit_policy",
                },
              },
              metadata_schema: {
                schema_key: "foodgo_user_metadata_v1",
                name: "FoodGo Metadata",
                version_number: 1,
                fields: [
                  {
                    name: "external_user_id",
                    field_type: "string",
                    required: true,
                    nullable: false,
                    has_default: false,
                    description: "",
                  },
                  {
                    name: "current_location",
                    field_type: "object",
                    required: true,
                    nullable: false,
                    has_default: false,
                    description: "",
                    properties: [
                      {
                        name: "lat",
                        field_type: "number",
                        required: true,
                        nullable: false,
                        has_default: false,
                        description: "",
                      },
                    ],
                  },
                  {
                    name: "dietary_tags",
                    field_type: "array",
                    required: false,
                    nullable: false,
                    has_default: false,
                    description: "",
                    items: {
                      name: "tag",
                      field_type: "string",
                      required: false,
                      nullable: false,
                      has_default: false,
                      description: "",
                    },
                  },
                ],
              },
              payload_mapping: {
                mapping_key: "foodgo_rest_payload_v1",
                name: "FoodGo REST",
                version_number: 1,
                adapter_type: "rest",
                base_template: {},
                field_mappings: [
                  {
                    target_path: "metadata.external_user_id",
                    source_kind: "metadata_path",
                    source_path: "external_user_id",
                    value_type: "string",
                    required: true,
                    nullable: false,
                    has_default: false,
                  },
                ],
              },
            },
            it_helpdesk_synthetic_bundle: {},
            foodgo_sample_workbook_base64: "UEsDBBQ=",
            it_helpdesk_sample_workbook_base64: "UEsDBBQ=",
            p7_report_columns: [],
          },
        };
      }
      if (url === "/api/v1/dataset-versions/{version_id}/integration-config") {
        return { data: null };
      }
      return { data: [] };
    }) as never);

    postMock.mockImplementation((async (url: string) => {
      if (url === "/api/v1/projects/{project_id}/workbook/inspect") {
        return {
          data: {
            filename: "synthetic_foodgo_sample.xlsx",
            source_checksum_sha256: "a".repeat(64),
            sheet_names: ["PRECONDITIONS", "Test data", "Traceability"],
            sheets: [],
          },
        };
      }
      if (url === "/api/v1/datasets/{dataset_id}/workbook/preview") {
        return {
          data: {
            source_filename: "synthetic_foodgo_sample.xlsx",
            source_checksum_sha256: "a".repeat(64),
            profile_key: "company_qa_six_field_v1",
            profile_version: 1,
            available_sheets: ["PRECONDITIONS", "Test data", "Traceability"],
            selected_sheet: "Test data",
            header_row: 1,
            total_rows: 3,
            valid_row_count: 3,
            invalid_row_count: 0,
            conversation_count: 2,
            blocking_issue_count: 0,
            warning_count: 0,
            can_publish: true,
            unmapped_columns: ["extra_notes"],
            compiled_conversations: [
              {
                conversation_key: "test_data_conv_0001",
                title: "Weather & Lunch",
                source_sheet: "Test data",
                session_policy: "new_session",
                source_row_numbers: [2, 3],
                turns: [
                  {
                    turn_index: 1,
                    source_row_number: 2,
                    input_payload: { text: "Troi mua" },
                    traceability_links: [
                      {
                        rule_id: "RULE-O1",
                        requirement_id: "REQ-WEATHER-01",
                        source_version: "v1.0",
                      },
                    ],
                  },
                ],
                resolved_metadata: { external_user_id: "syn_user_001" },
              },
            ],
            row_issues: [],
          },
        };
      }
      if (url === "/api/v1/projects/{project_id}/payload-mappings/dry-preview") {
        return {
          data: {
            is_valid: true,
            network_calls_made: 0,
            session_policy: "new_session",
            session_placeholder: "{{DRY_RUN_SESSION_NEW:test_data_conv_0001}}",
            rendered_payload: { message: "Troi mua", metadata: { external_user_id: "syn_user_001" } },
            issues: [],
          },
        };
      }
      return { data: {} };
    }) as never);

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <ToastProvider>
          <IntegrationPrepPanel
            projectId="proj-1"
            dataset={{
              id: "ds-1",
              project_id: "proj-1",
              name: "Synthetic Dataset",
              description: "",
              status: "active",
              current_draft_version_id: "ver-1",
              latest_published_version_id: null,
              draft_case_count: 0,
              published_version_count: 0,
              created_at: "2026-12-23T00:00:00Z",
              updated_at: "2026-12-23T00:00:00Z",
            }}
            activeVersion={{
              id: "ver-1",
              dataset_id: "ds-1",
              version_number: 1,
              status: "draft",
              is_immutable: false,
              draft_revision: 1,
              default_persona_id: null,
              variables: {},
              frozen_refs: null,
              content_hash: null,
              parent_version_id: null,
              published_at: null,
              created_at: "2026-12-23T00:00:00Z",
              updated_at: "2026-12-23T00:00:00Z",
              case_count: 0,
              ready_case_count: 0,
            }}
            locale="en"
            onRequestPublish={vi.fn()}
          />
        </ToastProvider>
      </QueryClientProvider>,
    );

    fireEvent.click(screen.getByTestId("p40-toggle-advanced"));
    const loadBtn = await screen.findByTestId("load-synthetic-foodgo");
    await waitFor(() => expect(loadBtn).not.toBeDisabled());
    fireEvent.click(loadBtn);

    const sheetSelect = await screen.findByTestId("p40-sheet-select");
    expect(sheetSelect).toHaveTextContent("Test data");

    fireEvent.click(screen.getByTestId("p40-preview-compile"));
    await screen.findByTestId("p40-compilation-summary");
    expect(screen.getByText(/2 conversations/i)).toBeInTheDocument();
    expect(screen.getByText(/Unmapped preserved: extra_notes/i)).toBeInTheDocument();
    expect(screen.getByTestId("p40-trace-links-test_data_conv_0001-1")).toHaveTextContent(
      "RULE-O1 / REQ-WEATHER-01 (v1.0)",
    );

    // Verify No-code column mapper, nested metadata object property, and nested payload mapper
    fireEvent.click(screen.getByTestId("p40-toggle-col-map"));
    expect(screen.getByTestId("p40-column-mapper")).toBeInTheDocument();
    expect(screen.getByTestId("p40-add-nested-prop-1")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("p40-add-nested-prop-1"));

    fireEvent.click(screen.getByTestId("p40-toggle-payload-mapper"));
    expect(screen.getByTestId("p40-payload-mapper")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("p40-add-payload-field"));

    fireEvent.click(screen.getByTestId("p40-dry-preview-btn"));
    const dryOut = await screen.findByTestId("p40-dry-preview-output");
    expect(dryOut.textContent).toContain("network_calls_made: 0");
    expect(dryOut.textContent).toContain("syn_user_001");
  });

  it("H06 IA400-02: edits saved profile secondary sheets, named preconditions, explicit traceability scope/version, and sends edited inline config instead of stale ID", async () => {
    const getMock = vi.mocked(apiClient.GET);
    const postMock = vi.mocked(apiClient.POST);
    postMock.mockClear();

    getMock.mockImplementation((async (url: string) => {
      if (url === "/api/v1/integration-prep/templates") {
        return {
          data: {
            foodgo_synthetic_bundle: {},
            it_helpdesk_synthetic_bundle: {
              target_id: "synthetic_it_helpdesk_json",
              profile: {
                profile_key: "it_helpdesk_assistant_v1",
                name: "IT Helpdesk",
                version_number: 1,
                preconditions_sheet_aliases: ["CONTEXT_PROFILES"],
                traceability_sheet_aliases: ["Policy Matrix"],
                column_mappings: { input_payload: ["employee_query"] },
                session_boundary_policy: {
                  mode: "marker_in_column",
                  reset_markers: ["#NEW_TICKET_SESSION"],
                  metadata_ref_prefixes: ["_TICKET_CTX_"],
                  missing_initial_boundary_policy: "require_explicit_policy",
                },
              },
              metadata_schema: {
                schema_key: "it_helpdesk_context_v1",
                name: "Helpdesk Context",
                version_number: 1,
                fields: [
                  {
                    name: "employee_id",
                    field_type: "string",
                    required: true,
                    nullable: false,
                    has_default: false,
                    description: "",
                  },
                ],
              },
              payload_mapping: {
                mapping_key: "it_helpdesk_json_payload_v1",
                name: "Helpdesk JSON",
                version_number: 1,
                adapter_type: "rest",
                base_template: {},
                field_mappings: [
                  {
                    target_path: "query",
                    source_kind: "input_text",
                    source_path: null,
                    value_type: "string",
                    required: true,
                    nullable: false,
                    has_default: false,
                  },
                ],
              },
            },
            foodgo_sample_workbook_base64: "UEsDBBQ=",
            it_helpdesk_sample_workbook_base64: "UEsDBBQ=",
            p7_report_columns: [],
          },
        };
      }
      if (url === "/api/v1/projects/{project_id}/import-profiles") {
        return {
          data: [
            {
              id: "saved-prof-1",
              project_id: "proj-1",
              profile_key: "it_helpdesk_assistant_v1",
              name: "IT Helpdesk",
              version_number: 1,
              status: "active",
              created_at: "2026-12-23T00:00:00Z",
              config: {
                profile_key: "it_helpdesk_assistant_v1",
                name: "IT Helpdesk",
                version_number: 1,
                preconditions_sheet_aliases: ["CONTEXT_PROFILES"],
                traceability_sheet_aliases: ["Policy Matrix"],
                column_mappings: { input_payload: ["employee_query"] },
                session_boundary_policy: {
                  mode: "marker_in_column",
                  reset_markers: ["#NEW_TICKET_SESSION"],
                  metadata_ref_prefixes: ["_TICKET_CTX_"],
                  missing_initial_boundary_policy: "require_explicit_policy",
                },
              },
            },
          ],
        };
      }
      if (url === "/api/v1/dataset-versions/{version_id}/integration-config") {
        return { data: null };
      }
      return { data: [] };
    }) as never);

    const captured: { body: Record<string, unknown> | null } = { body: null };
    postMock.mockImplementation((async (url: string, opts?: { body?: Record<string, unknown> }) => {
      if (url === "/api/v1/projects/{project_id}/workbook/inspect") {
        return {
          data: {
            filename: "synthetic_it_helpdesk_sample.xlsx",
            source_checksum_sha256: "b".repeat(64),
            sheet_names: ["CONTEXT_PROFILES", "Helpdesk Cases", "Policy Matrix"],
            sheets: [],
          },
        };
      }
      if (url === "/api/v1/datasets/{dataset_id}/workbook/preview") {
        captured.body = opts?.body ?? null;
        return {
          data: {
            source_filename: "synthetic_it_helpdesk_sample.xlsx",
            source_checksum_sha256: "b".repeat(64),
            profile_key: "it_helpdesk_assistant_v1",
            profile_version: 1,
            available_sheets: ["CONTEXT_PROFILES", "Helpdesk Cases", "Policy Matrix"],
            selected_sheet: "Helpdesk Cases",
            header_row: 1,
            total_rows: 2,
            valid_row_count: 2,
            invalid_row_count: 0,
            conversation_count: 1,
            blocking_issue_count: 0,
            warning_count: 0,
            can_publish: true,
            unmapped_columns: [],
            compiled_conversations: [],
            row_issues: [],
            payload_validation_summary: {
              is_valid: true,
              network_calls_made: 0,
              total_turns_checked: 2,
              failed_turn_count: 0,
              issues: [],
            },
          },
        };
      }
      return { data: {} };
    }) as never);

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <ToastProvider>
          <IntegrationPrepPanel
            projectId="proj-1"
            dataset={{
              id: "ds-hd",
              project_id: "proj-1",
              name: "IT Helpdesk",
              description: "",
              status: "active",
              current_draft_version_id: "ver-hd",
              latest_published_version_id: null,
              draft_case_count: 0,
              published_version_count: 0,
              created_at: "2026-12-23T00:00:00Z",
              updated_at: "2026-12-23T00:00:00Z",
            }}
            activeVersion={{
              id: "ver-hd",
              dataset_id: "ds-hd",
              version_number: 1,
              status: "draft",
              is_immutable: false,
              draft_revision: 1,
              default_persona_id: null,
              variables: {},
              frozen_refs: null,
              content_hash: null,
              parent_version_id: null,
              published_at: null,
              created_at: "2026-12-23T00:00:00Z",
              updated_at: "2026-12-23T00:00:00Z",
              case_count: 0,
              ready_case_count: 0,
            }}
            locale="en"
            onRequestPublish={vi.fn()}
          />
        </ToastProvider>
      </QueryClientProvider>,
    );

    fireEvent.click(screen.getByTestId("p40-toggle-advanced"));
    const loadHd = await screen.findByTestId("load-synthetic-helpdesk");
    await waitFor(() => expect(loadHd).not.toBeDisabled());
    fireEvent.click(loadHd);
    await screen.findByTestId("p40-sheet-select");

    // Select saved profile then edit secondary sheet aliases, add named precondition & trace rule
    const savedSelect = await screen.findByTestId("p40-saved-profile-select");
    fireEvent.click(savedSelect);
    fireEvent.click(await screen.findByRole("button", { name: /it_helpdesk_assistant_v1/i }));

    fireEvent.change(screen.getByTestId("p40-precond-sheets"), {
      target: { value: "CONTEXT_PROFILES, CUSTOM_CTX" },
    });
    expect(await screen.findByTestId("p40-profile-dirty-badge")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("p40-toggle-precond-builder"));
    fireEvent.click(screen.getByTestId("p40-add-precond-def"));
    fireEvent.change(screen.getByTestId("p40-precond-key-0"), {
      target: { value: "_TICKET_CTX_NOCODE" },
    });

    fireEvent.click(screen.getByTestId("p40-toggle-trace-builder"));
    fireEvent.click(screen.getByTestId("p40-add-trace-rule"));
    fireEvent.click(screen.getByTestId("p40-trace-scope-0"));
    fireEvent.click(screen.getByRole("button", { name: "flow" }));
    fireEvent.change(screen.getByTestId("p40-trace-target-0"), { target: { value: "network_l1" } });
    fireEvent.change(screen.getByTestId("p40-trace-rule-0"), { target: { value: "IT-NOCODE-01" } });

    fireEvent.click(screen.getByTestId("p40-preview-compile"));
    await screen.findByTestId("p40-payload-val-badge");
    expect(screen.getByTestId("p40-payload-val-badge")).toHaveTextContent("2/2 turns valid");

    // Verify stale saved profile ID was NOT sent; edited inline config WAS sent!
    expect(captured.body).not.toBeNull();
    expect(captured.body?.import_profile_id).toBeUndefined();
    const sentProf = captured.body?.profile_config as Record<string, unknown>;
    expect(sentProf.preconditions_sheet_aliases).toEqual(["CONTEXT_PROFILES", "CUSTOM_CTX"]);
    expect(sentProf.inline_precondition_defs).toHaveProperty("_TICKET_CTX_NOCODE");
    expect(
      (sentProf.inline_traceability_links as Array<Record<string, unknown>>)[0]?.scope,
    ).toBe("flow");
    expect(captured.body?.payload_mapping_config).toBeDefined();
  });
});
