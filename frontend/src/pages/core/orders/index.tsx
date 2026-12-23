import { Head } from "@/components/head"
import { ChevronDownIcon, PackageIcon, TagIcon } from "lucide-react";
import { useEffect, useMemo } from "react";
import { useLocation } from "react-router";

import { BulkActionBar } from "@/components/data-table/bulk-action-bar";
import { DataTable } from "@/components/data-table/data-table";
import { EmptyState } from "@/components/data-table/empty-state";
import { DataTableToolbar } from "@/components/data-table/toolbar";
import { useServerTable } from "@/components/data-table/use-server-table";
import { FullBleed } from "@/components/full-bleed";
import { orderColumns } from "@/components/orders/columns";
import {
    orderFilterSchema,
    parseListParams,
    saveView,
} from "@/components/orders/list-params";
import { useBulkChangeStatus } from "@/components/orders/mutations";
import {
    useOrders,
    useOrderStatuses,
    useShippingMethods,
} from "@/components/orders/queries";
import { StatusMenuItems } from "@/components/orders/status-menu";
import {
    StatusSelect,
    StatusSidebar,
    type StatusSelection,
} from "@/components/orders/status-sidebar";
import {
    ordersWord,
    type OrderRow,
    type OrderStatus,
    type StatusTree,
} from "@/components/orders/types";
import { PageBar } from "@/components/page-bar";
import { Button } from "@/components/ui/button";
import {
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { plural } from "@/lib/plural";

const EMPTY_TREE: StatusTree = { groups: [], ungrouped: [] };
const rowId = (row: OrderRow) => row.id;
const noun = (count: number) => plural(count, ordersWord);

export default function OrdersIndex() {
    const { search } = useLocation();
    const { view, filters, apiFilters, query } = useMemo(
        () => parseListParams(search),
        [search],
    );
    const { data, error, isFetching, isPlaceholderData } = useOrders(query);
    const statusTree = useOrderStatuses().data ?? EMPTY_TREE;
    const shippingMethods = useShippingMethods().data;
    const bulkChangeStatus = useBulkChangeStatus();

    useEffect(() => saveView(view), [view]);

    const filterSchema = useMemo(
        () => orderFilterSchema(shippingMethods ?? []),
        [shippingMethods],
    );
    const columns = useMemo(() => orderColumns(search), [search]);
    const table = useServerTable({
        url: "/orders",
        view,
        pagination: data,
        filterSchema,
        filters,
        fetching: isFetching && isPlaceholderData,
    });
    const { selection } = table;

    const rows = data?.items ?? [];
    const total = data?.total ?? 0;
    const pageIds = rows.map((order) => order.id);
    const pageSelected =
        pageIds.length > 0 && pageIds.every(selection.isSelected);
    const selectedCount = selection.count(total);

    const totalCount = [
        ...statusTree.ungrouped,
        ...statusTree.groups.flatMap((group) => group.statuses),
    ].reduce((sum, status) => sum + status.count, 0);

    const selected: StatusSelection = {
        status: view.status,
        group: view.group,
    };
    const select = (next: StatusSelection) => table.visit(next);

    const changeStatus = (status: OrderStatus) => {
        const ids = [...selection.ids];
        const target = selection.allMatching
            ? { all: true, filters: apiFilters, excluded_ids: ids }
            : { ids };
        bulkChangeStatus.mutate(
            { status, target },
            { onSuccess: () => selection.clear() },
        );
    };

    if (error && !data)
        return (
            <p className="text-destructive text-sm">
                Nie udało się wczytać danych: {error.message}
            </p>
        );

    return (
        <>
            <Head title="Zamówienia" />
            <PageBar
                breadcrumbs={[{ label: "Zamówienia" }]}
                actions={<Button disabled>Nowe zamówienie</Button>}
            />

            <FullBleed>
                <div className="grid flex-1 border-t lg:grid-cols-[14rem_minmax(0,1fr)]">
                    {/* Pozycje statusów mają własne px-2 - tekst w linii z tytułem strony. */}
                    <aside className="hidden border-r lg:block">
                        <div className="sticky top-0 py-3 pr-3 pl-[calc(var(--table-inset)-var(--spacing)*2)]">
                            <StatusSidebar
                                tree={statusTree}
                                total={totalCount}
                                value={selected}
                                onChange={select}
                            />
                        </div>
                    </aside>

                    <div className="flex min-w-0 flex-col">
                        <div className="px-(--table-inset) pt-3 lg:hidden">
                            <StatusSelect
                                tree={statusTree}
                                total={totalCount}
                                value={selected}
                                onChange={select}
                            />
                        </div>

                        <DataTableToolbar
                            id="orders"
                            server={table}
                            searchLabel="Szukaj po numerze, kliencie, e-mailu lub telefonie"
                        />

                        <DataTable<OrderRow>
                            data={rows}
                            loading={!data}
                            columns={columns}
                            rowId={rowId}
                            server={table}
                            selectable
                            rowLabel={(row) => `zamówienie ${row.number}`}
                            noun={noun}
                            className="min-w-[860px]"
                            empty={
                                table.filtered ? (
                                    <EmptyState
                                        icon={PackageIcon}
                                        title="Brak zamówień spełniających kryteria"
                                        action={
                                            <Button
                                                variant="outline"
                                                onClick={table.clearAll}
                                            >
                                                Wyczyść wyszukiwanie i filtry
                                            </Button>
                                        }
                                    />
                                ) : view.status || view.group ? (
                                    <EmptyState
                                        icon={PackageIcon}
                                        title="Brak zamówień w tym statusie"
                                    />
                                ) : (
                                    <EmptyState
                                        icon={PackageIcon}
                                        title="Brak zamówień"
                                        description="Pojawią się tu zamówienia z podłączonych kanałów i z transmisji live."
                                    />
                                )
                            }
                        />
                    </div>
                </div>
            </FullBleed>

            {/* Miejsce na pasek akcji, żeby nie zasłaniał ostatniego wiersza. */}
            {selectedCount > 0 && <div className="h-16" aria-hidden />}

            <BulkActionBar
                count={selectedCount}
                onClear={selection.clear}
                total={total}
                pageSelected={pageSelected}
                onPage={(value) => selection.setPage(pageIds, value)}
                onAll={selection.selectAll}
            >
                <DropdownMenu>
                    <DropdownMenuTrigger
                        render={
                            <Button variant="outline">
                                <TagIcon />
                                Zmień status
                                <ChevronDownIcon data-icon="inline-end" />
                            </Button>
                        }
                    />
                    <DropdownMenuContent
                        side="top"
                        align="start"
                        className="min-w-52"
                    >
                        <StatusMenuItems
                            tree={statusTree}
                            onSelect={changeStatus}
                        />
                    </DropdownMenuContent>
                </DropdownMenu>
            </BulkActionBar>
        </>
    );
}
