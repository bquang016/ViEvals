import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
} from "@tanstack/react-table";
import { cn } from "../ui";

export interface DataTableProps<TData> {
  data: TData[];
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  columns: ColumnDef<TData, any>[];
  loading?: boolean;
  emptyMessage?: string;
  selectedRowId?: string | null;
  getRowId?: (row: TData) => string;
  onRowClick?: (row: TData) => void;
  maxHeightClassName?: string;
  className?: string;
}

/**
 * Reusable TanStack Table v8 DataTable with Balanced-Compact density (36px header / 40px rows, DR-05, U03)
 * and sticky header + horizontal scroll ergonomics for 100-1,000-row QA tables (WS06).
 */
export function DataTable<TData>({
  data,
  columns,
  loading = false,
  emptyMessage = "No records found.",
  selectedRowId,
  getRowId,
  onRowClick,
  maxHeightClassName = "max-h-[65vh]",
  className,
}: DataTableProps<TData>) {
  const table = useReactTable({
    data,
    columns,
    getCoreRowModel: getCoreRowModel(),
    getRowId,
  });

  return (
    <div
      className={cn(
        "overflow-hidden rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)]",
        className,
      )}
    >
      <div className={cn("w-full overflow-x-auto overflow-y-auto", maxHeightClassName)}>
        <table className="w-full min-w-max border-collapse text-left text-[13px]">
          <thead className="sticky top-0 z-10 border-b border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] text-xs font-medium text-[var(--ve-text-muted)]">
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id} className="h-[var(--ve-row-header)]">
                {hg.headers.map((header) => (
                  <th key={header.id} className="whitespace-nowrap px-3 font-medium">
                    {header.isPlaceholder
                      ? null
                      : flexRender(header.column.columnDef.header, header.getContext())}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody className="divide-y divide-[var(--ve-border-subtle)]">
          {loading ? (
            Array.from({ length: 4 }).map((_, idx) => (
              <tr key={`skeleton-${idx}`} className="h-[var(--ve-row-data)]">
                <td colSpan={columns.length} className="px-3">
                  <div className="h-3.5 w-3/4 animate-pulse rounded bg-[var(--ve-bg-muted)]" />
                </td>
              </tr>
            ))
          ) : table.getRowModel().rows.length === 0 ? (
            <tr>
              <td
                colSpan={columns.length}
                className="px-3 py-8 text-center text-[var(--ve-text-muted)]"
              >
                {emptyMessage}
              </td>
            </tr>
          ) : (
            table.getRowModel().rows.map((row) => {
              const rowKey = getRowId ? getRowId(row.original) : row.id;
              const isSelected = Boolean(selectedRowId && rowKey === selectedRowId);
              return (
                <tr
                  key={row.id}
                  onClick={onRowClick ? () => onRowClick(row.original) : undefined}
                  onKeyDown={
                    onRowClick
                      ? (e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            onRowClick(row.original);
                          }
                        }
                      : undefined
                  }
                  tabIndex={onRowClick ? 0 : undefined}
                  data-selected={isSelected ? "true" : undefined}
                  className={cn(
                    "h-[var(--ve-row-data)] transition-colors duration-100 hover:bg-[var(--ve-bg-subtle)]",
                    onRowClick && "cursor-pointer",
                    isSelected && "bg-[var(--ve-bg-muted)]/75",
                  )}
                >
                  {row.getVisibleCells().map((cell) => (
                    <td key={cell.id} className="px-3">
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </td>
                  ))}
                </tr>
              );
            })
          )}
        </tbody>
      </table>
      </div>
    </div>
  );
}
