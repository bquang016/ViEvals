import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  createColumnHelper,
  flexRender,
  getCoreRowModel,
  useReactTable,
} from "@tanstack/react-table";
import { Archive, FileJson, Plus, Shield } from "lucide-react";
import { useMemo, useState } from "react";
import { apiClient, normalizeApiError } from "../api/client";
import type { components } from "../api/schema";
import { messages } from "../i18n/messages";
import { useAppStore } from "../store/useAppStore";
import { Button, Card, ErrorBanner, ModalDialog, SemanticBadge } from "./ui";

type ProjectRow = components["schemas"]["SyntheticProjectResponse"];
const colHelper = createColumnHelper<ProjectRow>();

export function ProjectsView() {
  const queryClient = useQueryClient();
  const { locale, setActiveProjectId, openTab } = useAppStore();
  const t = messages[locale];

  const [createOpen, setCreateOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [allowlistProjectId, setAllowlistProjectId] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Create form state
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [description, setDescription] = useState("");
  const [templateId, setTemplateId] = useState<"blank" | "foodgo_langflow" | "synthetic_json_rest">(
    "blank",
  );
  const [dataCls, setDataCls] = useState<"internal" | "restricted" | "public_synthetic">(
    "internal",
  );
  const [retentionDays, setRetentionDays] = useState(90);

  // Import JSON state
  const [importText, setImportText] = useState(
    JSON.stringify(
      {
        name: "Synthetic JSON Evaluation Project",
        slug: "syn-json-import",
        data_classification: "public_synthetic",
        retention_days: 90,
        targets: [
          {
            name: "Synthetic REST Bot",
            target_type: "chatbot",
            adapter_type: "rest",
            environment: "test",
            config: {
              endpoint_url: "http://127.0.0.1:8199/chat",
              http_method: "POST",
              auth_type: "none",
              response_text_path: "answer",
            },
          },
        ],
      },
      null,
      2,
    ),
  );
  const [previewResult, setPreviewResult] = useState<{
    valid: boolean;
    errors: string[];
    targetCount: number;
  } | null>(null);

  const projectsQuery = useQuery({
    queryKey: ["projects"],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/projects");
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const providersQuery = useQuery({
    queryKey: ["providers"],
    enabled: Boolean(allowlistProjectId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/providers");
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const allowlistQuery = useQuery({
    queryKey: ["project-allowlist", allowlistProjectId],
    enabled: Boolean(allowlistProjectId),
    queryFn: async () => {
      if (!allowlistProjectId) return [];
      const { data, error } = await apiClient.GET(
        "/api/v1/projects/{project_id}/provider-allowlist",
        { params: { path: { project_id: allowlistProjectId } } },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const createMutation = useMutation({
    mutationFn: async () => {
      setErrorMsg(null);
      const { data, error } = await apiClient.POST("/api/v1/projects", {
        body: {
          name,
          slug,
          description,
          template_id: templateId,
          data_classification: dataCls,
          retention_days: retentionDays,
        },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (created) => {
      setCreateOpen(false);
      setName("");
      setSlug("");
      setDescription("");
      setActiveProjectId(created.id);
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      void queryClient.invalidateQueries({ queryKey: ["overview"] });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  const archiveMutation = useMutation({
    mutationFn: async (projectId: string) => {
      const { error } = await apiClient.POST("/api/v1/projects/{project_id}/archive", {
        params: { path: { project_id: projectId } },
      });
      if (error) throw normalizeApiError(error);
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      void queryClient.invalidateQueries({ queryKey: ["overview"] });
    },
  });

  const previewMutation = useMutation({
    mutationFn: async () => {
      setErrorMsg(null);
      const parsed = JSON.parse(importText) as Record<string, unknown>;
      const { data, error } = await apiClient.POST("/api/v1/projects/import/preview", {
        body: { config_json: parsed },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (res) => {
      setPreviewResult({
        valid: res.valid,
        errors: res.errors ?? [],
        targetCount: res.target_count ?? 0,
      });
    },
    onError: (err: unknown) => {
      setPreviewResult({ valid: false, errors: [String(err)], targetCount: 0 });
    },
  });

  const commitImportMutation = useMutation({
    mutationFn: async () => {
      const parsed = JSON.parse(importText) as Record<string, unknown>;
      const { data, error } = await apiClient.POST("/api/v1/projects/import/commit", {
        body: { config_json: parsed },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (created) => {
      setImportOpen(false);
      setPreviewResult(null);
      setActiveProjectId(created.id);
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      void queryClient.invalidateQueries({ queryKey: ["overview"] });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  const addAllowlistMutation = useMutation({
    mutationFn: async (providerProfileId: string) => {
      if (!allowlistProjectId) return;
      const { error } = await apiClient.POST("/api/v1/projects/{project_id}/provider-allowlist", {
        params: { path: { project_id: allowlistProjectId } },
        body: { provider_profile_id: providerProfileId },
      });
      if (error) throw normalizeApiError(error);
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["project-allowlist", allowlistProjectId] });
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  const columns = useMemo(
    () => [
      colHelper.accessor("name", {
        header: t.projectName,
        cell: (info) => (
          <button
            type="button"
            onClick={() => {
              setActiveProjectId(info.row.original.id);
              openTab({
                id: "targets",
                kind: "targets",
                titleKey: "navTargets",
                projectId: info.row.original.id,
                closable: true,
              });
            }}
            className="font-medium text-[#2563EB] hover:underline dark:text-blue-400"
          >
            {info.getValue()}
          </button>
        ),
      }),
      colHelper.accessor("slug", {
        header: t.projectSlug,
        cell: (info) => <span className="font-mono text-xs text-slate-500">{info.getValue()}</span>,
      }),
      colHelper.accessor("data_classification", {
        header: t.dataClassification,
        cell: (info) => <SemanticBadge tone="neutral">{info.getValue()}</SemanticBadge>,
      }),
      colHelper.accessor("target_count", {
        header: "Targets",
        cell: (info) => <span className="font-mono tabular-nums">{info.getValue()}</span>,
      }),
      colHelper.accessor("allowed_provider_count", {
        header: "Providers",
        cell: (info) => <span className="font-mono tabular-nums">{info.getValue()}</span>,
      }),
      colHelper.display({
        id: "actions",
        header: "",
        cell: (info) => (
          <div className="flex justify-end gap-1.5">
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setAllowlistProjectId(info.row.original.id)}
            >
              <Shield className="h-3.5 w-3.5" />
              Allowlist
            </Button>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => archiveMutation.mutate(info.row.original.id)}
            >
              <Archive className="h-3.5 w-3.5" />
              {t.archiveProject}
            </Button>
          </div>
        ),
      }),
    ],
    [t, setActiveProjectId, openTab, archiveMutation],
  );

  const table = useReactTable({
    data: projectsQuery.data ?? [],
    columns,
    getCoreRowModel: getCoreRowModel(),
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-lg font-semibold">{t.navProjects}</h1>
        <div className="flex items-center gap-2">
          <Button size="sm" variant="secondary" onClick={() => setImportOpen(true)}>
            <FileJson className="h-3.5 w-3.5" />
            {t.importProjectJson}
          </Button>
          <Button
            size="sm"
            data-testid="open-create-project"
            onClick={() => setCreateOpen(true)}
          >
            <Plus className="h-3.5 w-3.5" />
            {t.createProject}
          </Button>
        </div>
      </div>

      <ErrorBanner message={errorMsg} />

      {/* Balanced-Compact TanStack Table v8 (36–40px rows per DR-05) */}
      <Card className="overflow-hidden">
        <table className="w-full border-collapse text-left text-xs">
          <thead className="border-b border-slate-200 bg-slate-50 text-slate-500 dark:border-slate-800 dark:bg-slate-900/80 dark:text-slate-400">
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id} className="h-9">
                {hg.headers.map((h) => (
                  <th key={h.id} className="px-3 font-medium">
                    {flexRender(h.column.columnDef.header, h.getContext())}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {table.getRowModel().rows.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-3 py-8 text-center text-slate-500">
                  {t.noProjects}
                </td>
              </tr>
            ) : (
              table.getRowModel().rows.map((row) => (
                <tr
                  key={row.id}
                  className="h-10 hover:bg-slate-50/70 dark:hover:bg-slate-800/40"
                >
                  {row.getVisibleCells().map((cell) => (
                    <td key={cell.id} className="px-3">
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </td>
                  ))}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </Card>

      {/* Create Project Dialog */}
      <ModalDialog open={createOpen} onOpenChange={setCreateOpen} title={t.createProject}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMutation.mutate();
          }}
          className="space-y-3 text-xs"
        >
          <label className="block">
            <span className="font-medium">{t.projectName}</span>
            <input
              name="project_name"
              value={name}
              onChange={(e) => {
                setName(e.target.value);
                if (!slug) {
                  setSlug(
                    e.target.value
                      .toLowerCase()
                      .replace(/[^a-z0-9]+/g, "-")
                      .replace(/^-|-$/g, ""),
                  );
                }
              }}
              required
              className="mt-1 h-9 w-full rounded-md border border-slate-200 bg-white px-2.5 text-sm dark:border-slate-700 dark:bg-slate-950"
            />
          </label>
          <label className="block">
            <span className="font-medium">{t.projectSlug}</span>
            <input
              name="project_slug"
              value={slug}
              onChange={(e) => setSlug(e.target.value)}
              required
              className="mt-1 h-9 w-full rounded-md border border-slate-200 bg-white px-2.5 font-mono text-xs dark:border-slate-700 dark:bg-slate-950"
            />
          </label>
          <div className="grid grid-cols-2 gap-3">
            <label className="block">
              <span className="font-medium">{t.projectTemplate}</span>
              <select
                value={templateId}
                onChange={(e) =>
                  setTemplateId(
                    e.target.value as "blank" | "foodgo_langflow" | "synthetic_json_rest",
                  )
                }
                className="mt-1 h-9 w-full rounded-md border border-slate-200 bg-white px-2 dark:border-slate-700 dark:bg-slate-950"
              >
                <option value="blank">Blank</option>
                <option value="foodgo_langflow">FoodGo Langflow Template</option>
                <option value="synthetic_json_rest">Synthetic JSON REST Target</option>
              </select>
            </label>
            <label className="block">
              <span className="font-medium">{t.dataClassification}</span>
              <select
                value={dataCls}
                onChange={(e) =>
                  setDataCls(e.target.value as "internal" | "restricted" | "public_synthetic")
                }
                className="mt-1 h-9 w-full rounded-md border border-slate-200 bg-white px-2 dark:border-slate-700 dark:bg-slate-950"
              >
                <option value="internal">internal</option>
                <option value="restricted">restricted</option>
                <option value="public_synthetic">public_synthetic</option>
              </select>
            </label>
          </div>
          <label className="block">
            <span className="font-medium">{t.retentionDays}</span>
            <input
              type="number"
              min={1}
              max={3650}
              value={retentionDays}
              onChange={(e) => setRetentionDays(Number(e.target.value))}
              className="mt-1 h-9 w-full rounded-md border border-slate-200 bg-white px-2.5 font-mono dark:border-slate-700 dark:bg-slate-950"
            />
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" size="sm" onClick={() => setCreateOpen(false)}>
              {t.cancel}
            </Button>
            <Button type="submit" size="sm" disabled={createMutation.isPending}>
              {t.save}
            </Button>
          </div>
        </form>
      </ModalDialog>

      {/* Import JSON Config Dialog */}
      <ModalDialog open={importOpen} onOpenChange={setImportOpen} title={t.importProjectJson}>
        <div className="space-y-3 text-xs">
          <textarea
            rows={10}
            value={importText}
            onChange={(e) => {
              setImportText(e.target.value);
              setPreviewResult(null);
            }}
            className="w-full rounded-md border border-slate-200 bg-slate-50 p-2.5 font-mono text-[11px] dark:border-slate-700 dark:bg-slate-950"
          />
          {previewResult && (
            <div className="rounded-md border border-slate-200 p-2.5 dark:border-slate-700">
              {previewResult.valid ? (
                <SemanticBadge tone="pass">
                  Valid ({previewResult.targetCount} target(s))
                </SemanticBadge>
              ) : (
                <div className="space-y-1 text-rose-600 dark:text-rose-400">
                  {previewResult.errors.map((e, i) => (
                    <p key={i}>• {e}</p>
                  ))}
                </div>
              )}
            </div>
          )}
          <div className="flex justify-end gap-2">
            <Button variant="secondary" size="sm" onClick={() => previewMutation.mutate()}>
              {t.preview}
            </Button>
            <Button
              size="sm"
              disabled={!previewResult?.valid || commitImportMutation.isPending}
              onClick={() => commitImportMutation.mutate()}
            >
              {t.commitImport}
            </Button>
          </div>
        </div>
      </ModalDialog>

      {/* Project Provider Allowlist Dialog */}
      <ModalDialog
        open={Boolean(allowlistProjectId)}
        onOpenChange={(open) => !open && setAllowlistProjectId(null)}
        title="Project Provider Allowlist (SEC04)"
      >
        <div className="space-y-3 text-xs">
          <div className="space-y-1.5">
            {(allowlistQuery.data ?? []).map((item) => (
              <div
                key={item.id}
                className="flex items-center justify-between rounded border border-slate-200 px-2.5 py-1.5 dark:border-slate-700"
              >
                <span>
                  <strong>{item.provider_name}</strong> ({item.provider_type})
                </span>
                <SemanticBadge tone="pass">Allowed</SemanticBadge>
              </div>
            ))}
          </div>
          <div className="border-t border-slate-200 pt-2 dark:border-slate-800">
            <p className="mb-1.5 font-medium">Add Shared Provider:</p>
            <div className="flex flex-wrap gap-1.5">
              {(providersQuery.data ?? []).map((p) => (
                <Button
                  key={p.id}
                  size="sm"
                  variant="secondary"
                  onClick={() => addAllowlistMutation.mutate(p.id)}
                >
                  + {p.name} ({p.provider_type})
                </Button>
              ))}
            </div>
          </div>
        </div>
      </ModalDialog>
    </div>
  );
}
