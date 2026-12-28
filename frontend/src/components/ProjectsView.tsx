import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createColumnHelper } from "@tanstack/react-table";
import { FileJson, MoreHorizontal, Plus, Shield } from "lucide-react";
import { useMemo, useState } from "react";
import { apiClient, normalizeApiError } from "../api/client";
import type { components } from "../api/schema";
import { messages } from "../i18n/messages";
import { useAppStore } from "../store/useAppStore";
import { DataTable, ErrorBanner, PageHeader } from "./shared";
import {
  Button,
  DropdownMenu,
  FormField,
  Input,
  ModalDialog,
  Select,
  SemanticBadge,
  Textarea,
  useToast,
} from "./ui";

type ProjectRow = components["schemas"]["SyntheticProjectResponse"];
const colHelper = createColumnHelper<ProjectRow>();

export function ProjectsView() {
  const queryClient = useQueryClient();
  const { locale, setActiveProjectId, openTab } = useAppStore();
  const { pushToast } = useToast();
  const t = messages[locale];

  const [createOpen, setCreateOpen] = useState(false);
  const [editProject, setEditProject] = useState<ProjectRow | null>(null);
  const [archiveTarget, setArchiveTarget] = useState<ProjectRow | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [allowlistProjectId, setAllowlistProjectId] = useState<string | null>(null);
  const [allowlistModelFilter, setAllowlistModelFilter] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [editName, setEditName] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [editDataCls, setEditDataCls] = useState<"internal" | "restricted" | "public_synthetic">(
    "internal",
  );
  const [editRetentionDays, setEditRetentionDays] = useState(90);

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
      pushToast({ tone: "success", title: created.name, description: "Project created." });
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      void queryClient.invalidateQueries({ queryKey: ["overview"] });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  const openEditProject = (proj: ProjectRow) => {
    setEditProject(proj);
    setEditName(proj.name);
    setEditDescription(proj.description ?? "");
    setEditDataCls(
      (proj.data_classification as "internal" | "restricted" | "public_synthetic") || "internal",
    );
    setEditRetentionDays(proj.retention_days ?? 90);
    setErrorMsg(null);
  };

  const updateMutation = useMutation({
    mutationFn: async () => {
      if (!editProject) return null;
      setErrorMsg(null);
      const { data, error } = await apiClient.PATCH("/api/v1/projects/{project_id}", {
        params: { path: { project_id: editProject.id } },
        body: {
          name: editName,
          description: editDescription,
          data_classification: editDataCls,
          retention_days: editRetentionDays,
        },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (updated) => {
      setEditProject(null);
      if (updated) {
        pushToast({ tone: "success", title: updated.name, description: "Project updated." });
      }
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
      setArchiveTarget(null);
      pushToast({ tone: "info", title: "Project archived" });
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      void queryClient.invalidateQueries({ queryKey: ["overview"] });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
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
      setErrorMsg(null);
      const parsedModels = allowlistModelFilter
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const { error } = await apiClient.POST("/api/v1/projects/{project_id}/provider-allowlist", {
        params: { path: { project_id: allowlistProjectId } },
        body: {
          provider_profile_id: providerProfileId,
          allowed_model_ids: parsedModels.length > 0 ? parsedModels : null,
        },
      });
      if (error) throw normalizeApiError(error);
    },
    onSuccess: () => {
      setAllowlistModelFilter("");
      void queryClient.invalidateQueries({ queryKey: ["project-allowlist", allowlistProjectId] });
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  const removeAllowlistMutation = useMutation({
    mutationFn: async (providerProfileId: string) => {
      if (!allowlistProjectId) return;
      setErrorMsg(null);
      const { error } = await apiClient.DELETE(
        "/api/v1/projects/{project_id}/provider-allowlist/{provider_profile_id}",
        {
          params: {
            path: {
              project_id: allowlistProjectId,
              provider_profile_id: providerProfileId,
            },
          },
        },
      );
      if (error) throw normalizeApiError(error);
    },
    onSuccess: () => {
      pushToast({ tone: "info", title: "Removed provider from project allowlist" });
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
            className="font-medium text-[var(--ve-brand-primary)] hover:underline"
          >
            {info.getValue()}
          </button>
        ),
      }),
      colHelper.accessor("slug", {
        header: t.projectSlug,
        cell: (info) => (
          <span className="font-mono text-xs text-[var(--ve-text-muted)]">{info.getValue()}</span>
        ),
      }),
      colHelper.accessor("data_classification", {
        header: t.dataClassification,
        cell: (info) => (
          <SemanticBadge tone="neutral" variant="outline">
            {info.getValue()}
          </SemanticBadge>
        ),
      }),
      colHelper.accessor("target_count", {
        header: locale === "vi" ? "Số Target" : "Targets",
        cell: (info) => <span className="font-mono tabular-nums">{info.getValue()}</span>,
      }),
      colHelper.accessor("allowed_provider_count", {
        header: locale === "vi" ? "Số Provider" : "Providers",
        cell: (info) => <span className="font-mono tabular-nums">{info.getValue()}</span>,
      }),
      colHelper.display({
        id: "actions",
        header: "",
        cell: (info) => (
          <div className="flex items-center justify-end gap-1.5">
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setAllowlistProjectId(info.row.original.id)}
            >
              <Shield className="h-3.5 w-3.5" />
              {locale === "vi" ? "Quyền Provider" : "Allowlist"}
            </Button>
            <DropdownMenu
              triggerLabel={`Actions for ${info.row.original.name}`}
              trigger={<MoreHorizontal className="h-4 w-4 text-[var(--ve-text-secondary)]" aria-hidden="true" />}
              items={[
                {
                  id: "open-targets",
                  label: t.navTargets,
                  onSelect: () => {
                    setActiveProjectId(info.row.original.id);
                    openTab({
                      id: "targets",
                      kind: "targets",
                      titleKey: "navTargets",
                      projectId: info.row.original.id,
                      closable: true,
                    });
                  },
                },
                {
                  id: "edit-project",
                  label: locale === "vi" ? "Chỉnh sửa dự án" : "Edit project",
                  onSelect: () => openEditProject(info.row.original),
                },
                {
                  id: "allowlist",
                  label: locale === "vi" ? "Danh sách Provider được phép" : "Provider allowlist",
                  onSelect: () => setAllowlistProjectId(info.row.original.id),
                },
                {
                  id: "archive",
                  label: t.archiveProject,
                  danger: true,
                  onSelect: () => setArchiveTarget(info.row.original),
                },
              ]}
            />
          </div>
        ),
      }),
    ],
    [t, locale, setActiveProjectId, openTab],
  );

  return (
    <div className="space-y-4">
      <PageHeader
        title={t.navProjects}
        actions={
          <>
            <Button size="sm" variant="secondary" onClick={() => setImportOpen(true)}>
              <FileJson className="h-3.5 w-3.5" />
              {t.importProjectJson}
            </Button>
            <Button size="sm" data-testid="open-create-project" onClick={() => setCreateOpen(true)}>
              <Plus className="h-3.5 w-3.5" />
              {t.createProject}
            </Button>
          </>
        }
      />

      <ErrorBanner message={errorMsg} />

      <DataTable
        data={projectsQuery.data ?? []}
        columns={columns}
        loading={projectsQuery.isLoading}
        emptyMessage={t.noProjects}
        getRowId={(r) => r.id}
      />

      <ModalDialog open={createOpen} onOpenChange={setCreateOpen} title={t.createProject}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMutation.mutate();
          }}
          className="space-y-3"
        >
          <FormField label={t.projectName} htmlFor="proj-name" required>
            <Input
              id="proj-name"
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
            />
          </FormField>
          <FormField label={t.projectSlug} htmlFor="proj-slug" required>
            <Input
              id="proj-slug"
              name="project_slug"
              mono
              value={slug}
              onChange={(e) => setSlug(e.target.value)}
              required
            />
          </FormField>
          <div className="grid grid-cols-2 gap-3">
            <FormField label={t.projectTemplate} htmlFor="proj-tpl">
              <Select
                id="proj-tpl"
                className="w-full"
                value={templateId}
                onChange={(e) =>
                  setTemplateId(
                    e.target.value as "blank" | "foodgo_langflow" | "synthetic_json_rest",
                  )
                }
              >
                <option value="blank">Blank</option>
                <option value="foodgo_langflow">FoodGo Langflow Template</option>
                <option value="synthetic_json_rest">Synthetic JSON REST Target</option>
              </Select>
            </FormField>
            <FormField label={t.dataClassification} htmlFor="proj-cls">
              <Select
                id="proj-cls"
                className="w-full"
                value={dataCls}
                onChange={(e) =>
                  setDataCls(e.target.value as "internal" | "restricted" | "public_synthetic")
                }
              >
                <option value="internal">internal</option>
                <option value="restricted">restricted</option>
                <option value="public_synthetic">public_synthetic</option>
              </Select>
            </FormField>
          </div>
          <FormField label={t.retentionDays} htmlFor="proj-ret">
            <Input
              id="proj-ret"
              type="number"
              mono
              min={1}
              max={3650}
              value={retentionDays}
              onChange={(e) => setRetentionDays(Number(e.target.value))}
            />
          </FormField>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" size="sm" onClick={() => setCreateOpen(false)}>
              {t.cancel}
            </Button>
            <Button type="submit" size="sm" loading={createMutation.isPending}>
              {t.save}
            </Button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog open={importOpen} onOpenChange={setImportOpen} title={t.importProjectJson}>
        <div className="space-y-3 text-xs">
          <Textarea
            rows={10}
            mono
            value={importText}
            onChange={(e) => {
              setImportText(e.target.value);
              setPreviewResult(null);
            }}
          />
          {previewResult && (
            <div className="rounded-md border border-[var(--ve-border-default)] p-2.5">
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
              disabled={!previewResult?.valid}
              loading={commitImportMutation.isPending}
              onClick={() => commitImportMutation.mutate()}
            >
              {t.commitImport}
            </Button>
          </div>
        </div>
      </ModalDialog>

      <ModalDialog
        open={Boolean(editProject)}
        onOpenChange={(open) => !open && setEditProject(null)}
        title="Edit Project"
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            updateMutation.mutate();
          }}
          className="space-y-3"
        >
          <FormField label={t.projectName} htmlFor="edit-proj-name" required>
            <Input
              id="edit-proj-name"
              name="edit_project_name"
              value={editName}
              onChange={(e) => setEditName(e.target.value)}
              required
            />
          </FormField>
          <FormField label="Description" htmlFor="edit-proj-desc">
            <Textarea
              id="edit-proj-desc"
              name="edit_project_description"
              rows={2}
              value={editDescription}
              onChange={(e) => setEditDescription(e.target.value)}
            />
          </FormField>
          <div className="grid grid-cols-2 gap-3">
            <FormField label={t.dataClassification} htmlFor="edit-proj-cls">
              <Select
                id="edit-proj-cls"
                className="w-full"
                value={editDataCls}
                onChange={(e) =>
                  setEditDataCls(e.target.value as "internal" | "restricted" | "public_synthetic")
                }
              >
                <option value="internal">internal</option>
                <option value="restricted">restricted</option>
                <option value="public_synthetic">public_synthetic</option>
              </Select>
            </FormField>
            <FormField label={t.retentionDays} htmlFor="edit-proj-ret">
              <Input
                id="edit-proj-ret"
                type="number"
                mono
                min={1}
                max={3650}
                value={editRetentionDays}
                onChange={(e) => setEditRetentionDays(Number(e.target.value))}
              />
            </FormField>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" size="sm" onClick={() => setEditProject(null)}>
              {t.cancel}
            </Button>
            <Button type="submit" size="sm" loading={updateMutation.isPending}>
              {t.save}
            </Button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog
        open={Boolean(archiveTarget)}
        onOpenChange={(open) => !open && setArchiveTarget(null)}
        title={t.archiveProject}
        description={
          archiveTarget
            ? `Soft-archive "${archiveTarget.name}"? Historical data is preserved and never hard-deleted.`
            : undefined
        }
      >
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="secondary" size="sm" onClick={() => setArchiveTarget(null)}>
            {t.cancel}
          </Button>
          <Button
            variant="danger"
            size="sm"
            loading={archiveMutation.isPending}
            onClick={() => archiveTarget && archiveMutation.mutate(archiveTarget.id)}
          >
            {t.archiveProject}
          </Button>
        </div>
      </ModalDialog>

      <ModalDialog
        open={Boolean(allowlistProjectId)}
        onOpenChange={(open) => !open && setAllowlistProjectId(null)}
        title="Project Provider Allowlist (SEC04)"
      >
        <div className="space-y-3 text-xs">
          {(allowlistQuery.data ?? []).length === 0 ? (
            <p className="text-[var(--ve-text-muted)]">No providers allowlisted for this project yet.</p>
          ) : (
            <div className="space-y-1.5">
              {(allowlistQuery.data ?? []).map((item) => (
                <div
                  key={item.id}
                  className="flex items-center justify-between gap-2 rounded-lg border border-[var(--ve-border-default)] px-2.5 py-1.5"
                >
                  <div>
                    <span className="font-medium">{item.provider_name}</span>{" "}
                    <span className="font-mono text-[10px] text-[var(--ve-text-muted)]">
                      ({item.provider_type})
                    </span>
                    {item.allowed_model_ids && item.allowed_model_ids.length > 0 && (
                      <div className="font-mono text-[10px] text-[var(--ve-text-muted)]">
                        Models: {item.allowed_model_ids.join(", ")}
                      </div>
                    )}
                  </div>
                  <div className="flex items-center gap-1.5">
                    <SemanticBadge tone="pass">Allowed</SemanticBadge>
                    <Button
                      size="sm"
                      variant="danger"
                      onClick={() => removeAllowlistMutation.mutate(item.provider_profile_id)}
                      loading={removeAllowlistMutation.isPending}
                    >
                      Remove
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
          <div className="space-y-2 border-t border-[var(--ve-border-default)] pt-2">
            <FormField
              label="Optional Allowed Model IDs (comma-separated)"
              htmlFor="allow-models-input"
              hint="Leave empty to permit all discovered eligible models for the selected provider."
            >
              <Input
                id="allow-models-input"
                mono
                value={allowlistModelFilter}
                onChange={(e) => setAllowlistModelFilter(e.target.value)}
                placeholder="e.g. deepseek-chat, deepseek-reasoner"
              />
            </FormField>
            <p className="font-medium">Add Shared Provider:</p>
            <div className="flex flex-wrap gap-1.5">
              {(providersQuery.data ?? []).map((p) => (
                <Button
                  key={p.id}
                  size="sm"
                  variant="secondary"
                  disabled={!p.is_enabled}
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
