import { type ColumnDef } from "@tanstack/react-table";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { UiKitGallery } from "../components/dev/UiKitGallery";
import { DataTable, EmptyState, ErrorBanner, LoadingSkeleton, PageHeader } from "../components/shared";
import {
  Button,
  Checkbox,
  Drawer,
  DropdownMenu,
  FormField,
  Input,
  ModalDialog,
  PasswordInput,
  SearchableCombobox,
  SelectMenu,
  SemanticBadge,
  StepIndicator,
  ToastProvider,
  Tooltip,
  useToast,
} from "../components/ui";

function ToastHarness() {
  const { pushToast } = useToast();
  return (
    <Button onClick={() => pushToast({ title: "Saved profile", description: "Done", tone: "success" })}>
      Trigger toast
    </Button>
  );
}

describe("Phase 2.1 UI Kit Primitives & Shared Components", () => {
  it("supports Button loading, disabled, and click handling", () => {
    const onClick = vi.fn();
    const { rerender } = render(<Button onClick={onClick}>Save</Button>);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(onClick).toHaveBeenCalledTimes(1);

    rerender(
      <Button loading onClick={onClick}>
        Save
      </Button>,
    );
    const btn = screen.getByRole("button", { name: /Save/ });
    expect(btn).toBeDisabled();
    expect(btn).toHaveAttribute("aria-busy", "true");
    fireEvent.click(btn);
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("renders FormField with accessible label, error alert, and PasswordInput visibility toggle", () => {
    render(
      <FormField htmlFor="secret-field" label="API Key" required error="API key is required">
        <PasswordInput id="secret-field" hasError placeholder="sk-..." />
      </FormField>,
    );

    const input = screen.getByLabelText(/API Key/) as HTMLInputElement;
    expect(input.type).toBe("password");
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("alert")).toHaveTextContent("API key is required");

    const toggleBtn = screen.getByRole("button", { name: /Show password/i });
    fireEvent.click(toggleBtn);
    expect(input.type).toBe("text");
  });

  it("renders Input and Checkbox with accessible states", () => {
    const onChange = vi.fn();
    render(
      <div>
        <Input aria-label="Workspace Name" defaultValue="ViEval" />
        <Checkbox label="Set as default" description="Applies to new runs" onChange={onChange} />
      </div>,
    );

    expect(screen.getByLabelText("Workspace Name")).toHaveValue("ViEval");
    const checkbox = screen.getByLabelText(/Set as default/);
    fireEvent.click(checkbox);
    expect(onChange).toHaveBeenCalledTimes(1);
  });

  it("filters and selects only provided options in SearchableCombobox (blocks disabled options)", () => {
    const onSelect = vi.fn();
    render(
      <SearchableCombobox
        value="deepseek-chat"
        onSelect={onSelect}
        options={[
          { value: "deepseek-chat", label: "deepseek-chat", sublabel: "General chat" },
          { value: "deepseek-reasoner", label: "deepseek-reasoner", sublabel: "Reasoning" },
          { value: "legacy-disabled", label: "legacy-disabled", disabled: true },
        ]}
      />,
    );

    const searchInput = screen.getByRole("combobox");
    fireEvent.change(searchInput, { target: { value: "legacy" } });
    const disabledSelectBtn = screen.getByRole("button", { name: "Select" });
    expect(disabledSelectBtn).toBeDisabled();
    fireEvent.click(disabledSelectBtn);
    expect(onSelect).not.toHaveBeenCalled();

    fireEvent.change(searchInput, { target: { value: "reasoner" } });
    fireEvent.click(screen.getByRole("button", { name: "Select" }));
    expect(onSelect).toHaveBeenCalledWith("deepseek-reasoner");

    // Keyboard navigation (R05): Escape clears query, ArrowDown skips disabled, Enter selects
    fireEvent.keyDown(searchInput, { key: "Escape" });
    expect(searchInput).toHaveValue("");
    fireEvent.keyDown(searchInput, { key: "ArrowDown" });
    fireEvent.keyDown(searchInput, { key: "ArrowDown" });
    expect(searchInput).toHaveAttribute("aria-controls");
    expect(searchInput).toHaveAttribute("aria-activedescendant");
    fireEvent.keyDown(searchInput, { key: "Enter" });
    expect(onSelect).toHaveBeenLastCalledWith("deepseek-reasoner");
  });

  it("opens and closes ModalDialog and Drawer via Escape key and close button", () => {
    const onModalOpenChange = vi.fn();
    const onDrawerOpenChange = vi.fn();
    const { rerender } = render(
      <ModalDialog open title="Create Project" onOpenChange={onModalOpenChange}>
        <p>Modal content</p>
      </ModalDialog>,
    );

    expect(screen.getByText("Create Project")).toBeInTheDocument();
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
    expect(onModalOpenChange).toHaveBeenCalledWith(false);

    rerender(
      <Drawer open title="Target Inspector" onOpenChange={onDrawerOpenChange}>
        <p>Drawer content</p>
      </Drawer>,
    );
    expect(screen.getByText("Target Inspector")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Close drawer" }));
    expect(onDrawerOpenChange).toHaveBeenCalledWith(false);
  });

  it("opens DropdownMenu with full keyboard navigation (Arrow/Home/End/Enter/Escape, skips disabled) and shows Tooltip on focus", () => {
    const onDuplicate = vi.fn();
    const onDelete = vi.fn();
    const onDisabled = vi.fn();
    render(
      <div>
        <DropdownMenu
          trigger={<span>Actions</span>}
          triggerLabel="Row Actions"
          items={[
            { id: "dup", label: "Duplicate", onSelect: onDuplicate },
            { id: "dis", label: "Unavailable", disabled: true, onSelect: onDisabled },
            { id: "del", label: "Delete", danger: true, onSelect: onDelete },
          ]}
        />
        <Tooltip content="Balanced-Compact density">
          <button type="button">Hover target</button>
        </Tooltip>
      </div>,
    );

    const menuTrigger = screen.getByRole("button", { name: "Row Actions" });
    menuTrigger.focus();
    fireEvent.keyDown(menuTrigger, { key: "ArrowDown" });
    expect(menuTrigger).toHaveAttribute("aria-expanded", "true");
    expect(menuTrigger).toHaveAttribute("aria-controls");
    const dupItem = screen.getByRole("menuitem", { name: "Duplicate" });
    const delItem = screen.getByRole("menuitem", { name: "Delete" });
    expect(document.activeElement).toBe(dupItem);

    // ArrowDown skips disabled "Unavailable" and focuses "Delete"
    fireEvent.keyDown(dupItem, { key: "ArrowDown" });
    expect(document.activeElement).toBe(delItem);

    // Home returns focus to first enabled item ("Duplicate"), End jumps to "Delete"
    fireEvent.keyDown(delItem, { key: "Home" });
    expect(document.activeElement).toBe(dupItem);
    fireEvent.keyDown(dupItem, { key: "End" });
    expect(document.activeElement).toBe(delItem);

    // Escape closes menu and restores focus to trigger
    fireEvent.keyDown(delItem, { key: "Escape" });
    expect(menuTrigger).toHaveAttribute("aria-expanded", "false");
    expect(document.activeElement).toBe(menuTrigger);

    // Re-open with ArrowUp (focuses last enabled item), press Enter -> invokes Delete & restores focus
    fireEvent.keyDown(menuTrigger, { key: "ArrowUp" });
    const delItem2 = screen.getByRole("menuitem", { name: "Delete" });
    expect(document.activeElement).toBe(delItem2);
    fireEvent.keyDown(delItem2, { key: "Enter" });
    expect(onDelete).toHaveBeenCalledTimes(1);
    expect(onDisabled).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(menuTrigger);

    const trigger = screen.getByRole("button", { name: "Hover target" });
    fireEvent.focus(trigger);
    expect(screen.getByRole("tooltip")).toHaveTextContent("Balanced-Compact density");
    fireEvent.blur(trigger);
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
  });

  it("pushes and dismisses notifications via ToastProvider", () => {
    render(
      <ToastProvider>
        <ToastHarness />
      </ToastProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Trigger toast" }));
    expect(screen.getByText("Saved profile")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Dismiss notification" }));
    expect(screen.queryByText("Saved profile")).not.toBeInTheDocument();
  });

  it("renders all SemanticBadge tones and shared state components", () => {
    render(
      <div>
        <PageHeader title="Shared Header" subtitle="Subheading" />
        <SemanticBadge tone="pass">Pass</SemanticBadge>
        <SemanticBadge tone="fail" variant="dot">Error</SemanticBadge>
        <SemanticBadge tone="blocked" variant="outline">Production</SemanticBadge>
        <SemanticBadge tone="not_evaluated">Not Evaluated</SemanticBadge>
        <SemanticBadge tone="uncertain">Uncertain</SemanticBadge>
        <SemanticBadge tone="running">Running</SemanticBadge>
        <SemanticBadge tone="neutral">Neutral</SemanticBadge>
        <ErrorBanner message="Something failed" />
        <EmptyState title="Empty title" description="No rows yet" />
        <LoadingSkeleton rows={2} />
      </div>,
    );

    expect(screen.getByText("Shared Header")).toBeInTheDocument();
    expect(screen.getByText("Pass")).toBeInTheDocument();
    expect(screen.getByText("Error")).toBeInTheDocument();
    expect(screen.getByText("Production")).toBeInTheDocument();
    expect(screen.getByText("Uncertain")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Something failed");
    expect(screen.getByText("Empty title")).toBeInTheDocument();
  });

  it("opens custom SelectMenu popover and supports keyboard navigation + focus restoration", () => {
    const onChange = vi.fn();
    render(
      <SelectMenu
        ariaLabel="Choose environment"
        value="test"
        onChange={onChange}
        options={[
          { value: "test", label: "Test" },
          { value: "staging", label: "Staging" },
          { value: "disabled-env", label: "Disabled Env", disabled: true },
        ]}
      />,
    );

    const trigger = screen.getByRole("combobox", { name: "Choose environment" });
    fireEvent.click(trigger);
    fireEvent.click(screen.getByRole("button", { name: "Staging" }));
    expect(onChange).toHaveBeenCalledWith("staging");

    // Keyboard open, ArrowDown, Enter, and Escape focus restoration (R05)
    trigger.focus();
    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(trigger).toHaveAttribute("aria-controls");
    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    fireEvent.keyDown(trigger, { key: "Enter" });
    expect(onChange).toHaveBeenLastCalledWith("staging");
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(document.activeElement).toBe(trigger);

    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    fireEvent.keyDown(trigger, { key: "Escape" });
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(document.activeElement).toBe(trigger);
  });

  it("supports DataTable loading, empty state, and keyboard/mouse row activation", () => {
    interface RowItem {
      id: string;
      name: string;
    }
    const columns: ColumnDef<RowItem>[] = [{ header: "Name", accessorKey: "name" }];
    const onRowClick = vi.fn();

    const { rerender } = render(
      <DataTable data={[]} columns={columns} loading emptyMessage="No records" />,
    );
    expect(screen.queryByText("No records")).not.toBeInTheDocument();

    rerender(<DataTable data={[]} columns={columns} loading={false} emptyMessage="No records" />);
    expect(screen.getByText("No records")).toBeInTheDocument();

    const rows: RowItem[] = [{ id: "r1", name: "FoodGo Bot" }];
    rerender(<DataTable data={rows} columns={columns} onRowClick={onRowClick} />);

    const cell = screen.getByText("FoodGo Bot");
    const rowEl = cell.closest("tr")!;
    fireEvent.click(rowEl);
    fireEvent.keyDown(rowEl, { key: "Enter" });
    expect(onRowClick).toHaveBeenCalledTimes(2);
    expect(onRowClick).toHaveBeenCalledWith(rows[0]);
  });

  it("renders dev-only UiKitGallery with synthetic data and Light/System theme options only", () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    render(
      <ToastProvider>
        <UiKitGallery />
      </ToastProvider>,
    );

    expect(screen.getByTestId("dev-ui-kit-gallery")).toBeInTheDocument();
    expect(screen.getAllByText(/Inter/).length).toBeGreaterThan(0);
    const themeSelect = screen.getByLabelText(/Giao diện|Theme/) as HTMLSelectElement;
    expect(Array.from(themeSelect.options).map((o) => o.value)).toEqual(["system", "light"]);
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("renders StepIndicator with sequential locking and only fires onStepClick for unlocked steps", () => {
    const onStepClick = vi.fn();
    render(
      <StepIndicator
        orientation="vertical"
        showProgressBar
        progressLabel="Bước 2 / 4"
        onStepClick={onStepClick}
        steps={[
          { id: 1, title: "Chọn chatbot", summary: "FoodGo · v1", status: "completed", testId: "s-1" },
          { id: 2, title: "Bộ dữ liệu", status: "current", testId: "s-2" },
          { id: 3, title: "Cách chấm điểm", status: "locked", testId: "s-3" },
        ]}
      />,
    );

    expect(screen.getByText("Bước 2 / 4")).toBeInTheDocument();
    expect(screen.getByText("FoodGo · v1")).toBeInTheDocument();
    expect(screen.getByTestId("s-2")).toHaveAttribute("aria-current", "step");
    expect(screen.getByTestId("s-3")).toBeDisabled();

    fireEvent.click(screen.getByTestId("s-3"));
    expect(onStepClick).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("s-1"));
    expect(onStepClick).toHaveBeenCalledWith(1);
  });
});
