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

    const loadBtn = await screen.findByTestId("load-synthetic-foodgo");
    await waitFor(() => expect(loadBtn).not.toBeDisabled());
    fireEvent.click(loadBtn);

    const sheetSelect = await screen.findByTestId("p40-sheet-select");
    expect((sheetSelect as HTMLSelectElement).value).toBe("Test data");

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
});
