import { Head } from "@/components/head"
import { Link } from "@/components/link"
import { ChevronLeftIcon, ChevronRightIcon } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useLocation, useParams } from "react-router";

import { formatDate } from "@/components/inventory/types";
import {
    AddressCard,
    CustomFieldsSection,
    DocumentsSection,
    InfoSection,
    PanelSection,
} from "@/components/orders/order-blocks";
import {
    PaymentSection,
    ShippingSection,
    StatusSection,
} from "@/components/orders/order-info";
import { ItemsCard } from "@/components/orders/items-card";
import { SOURCE_LABELS } from "@/components/orders/labels";
import { parseListParams } from "@/components/orders/list-params";
import { useUpdateNotes } from "@/components/orders/mutations";
import {
    useCustomFields,
    useOrder,
    useOrderNeighbors,
    useOrderStatuses,
    useShippingMethods,
} from "@/components/orders/queries";
import { OrderStatusBadge } from "@/components/orders/status-badge";
import type {
    CustomFieldDefinition,
    Order,
    StatusChange,
    StatusTree,
} from "@/components/orders/types";
import { PageBar } from "@/components/page-bar";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";

type Navigation = {
    list: string;
    previous: string | null;
    next: string | null;
};

type Props = {
    order: Order;
    statusTree: StatusTree;
    navigation: Navigation;
    customFields: CustomFieldDefinition[];
    shippingMethods: string[];
};

// Adres karty niesie parametry listy, z której ją otwarto - stąd powrót i strzałki.
export default function OrderPage() {
    const id = Number(useParams().id);
    const { search } = useLocation();
    const order = useOrder(id);
    const statuses = useOrderStatuses();
    const customFields = useCustomFields();
    const shippingMethods = useShippingMethods();
    const neighbors = useOrderNeighbors(id, parseListParams(search).query).data;

    if (
        !order.data ||
        !statuses.data ||
        !customFields.data ||
        !shippingMethods.data
    ) {
        const error =
            order.error ??
            statuses.error ??
            customFields.error ??
            shippingMethods.error;
        return error ? (
            <p className="text-destructive text-sm">
                Nie udało się wczytać danych: {error.message}
            </p>
        ) : null;
    }

    const path = (orderId?: number | null) =>
        orderId ? `/orders/${orderId}${search}` : null;
    return (
        // Przejście do innego zamówienia zaczyna z czystymi formularzami.
        <OrderShow
            key={id}
            order={order.data}
            statusTree={statuses.data}
            customFields={customFields.data}
            shippingMethods={shippingMethods.data}
            navigation={{
                list: `/orders${search}`,
                previous: path(neighbors?.previous_id),
                next: path(neighbors?.next_id),
            }}
        />
    );
}

function OrderShow({
    order,
    statusTree,
    navigation,
    customFields,
    shippingMethods,
}: Props) {
    return (
        <>
            <Head title={`Zamówienie ${order.number}`} />
            <PageBar
                breadcrumbs={[
                    { label: "Zamówienia", href: navigation.list },
                    { label: <OrderTitle order={order} /> },
                ]}
                actions={<OrderNavigation navigation={navigation} />}
            />

            <div className="flex flex-col gap-4">
                <OrderBar
                    order={order}
                    statusTree={statusTree}
                    shippingMethods={shippingMethods}
                />
                <ItemsCard
                    orderId={order.id}
                    items={order.items}
                    currency={order.currency}
                    stockLocked={
                        order.stock_state === "deducted" ||
                        order.stock_state === "returned"
                    }
                />
                <OrderInfoPanel order={order} customFields={customFields} />
                {/* Dostawa, faktura i punkt odbioru obok siebie, gdy jest miejsce. */}
                <div className="@container">
                    <div className="grid gap-4 @2xl:grid-cols-2 @5xl:grid-cols-3">
                        <AddressCard
                            orderId={order.id}
                            kind="shipping"
                            address={order.shipping_address}
                        />
                        <AddressCard
                            orderId={order.id}
                            kind="billing"
                            address={order.billing_address}
                            wantsInvoice={order.wants_invoice}
                        />
                        {/* Przy dwóch kolumnach punkt odbioru na całą szerokość - bez pustego miejsca obok. */}
                        <div className="@2xl:col-span-2 @5xl:col-span-1 [&>*]:h-full">
                            <AddressCard
                                orderId={order.id}
                                kind="pickup"
                                address={order.pickup_point}
                            />
                        </div>
                    </div>
                </div>
                <HistoryCard changes={order.status_changes} />
            </div>
        </>
    );
}

function OrderTitle({ order }: { order: Order }) {
    return (
        <>
            {order.number}
            {order.customer_name && (
                <span className="text-muted-foreground ml-3 font-normal">
                    {order.customer_name}
                </span>
            )}
        </>
    );
}

// Poprzednie / następne zamówienie na liście, z której przyszliśmy.
function OrderNavigation({ navigation }: { navigation: Navigation }) {
    const arrow = (href: string | null, label: string, icon: ReactNode) =>
        href ? (
            <Link
                href={href}
                className={buttonVariants({ variant: "outline", size: "icon" })}
                aria-label={label}
                title={label}
            >
                {icon}
            </Link>
        ) : (
            <Button variant="outline" size="icon" disabled aria-label={label}>
                {icon}
            </Button>
        );

    return (
        <div className="flex gap-1">
            {arrow(
                navigation.previous,
                "Poprzednie zamówienie",
                <ChevronLeftIcon />,
            )}
            {arrow(
                navigation.next,
                "Następne zamówienie",
                <ChevronRightIcon />,
            )}
        </div>
    );
}

// Pasek nad produktami: status, płatność i dostawa. Linie między sekcjami to tło prześwitujące
// przez odstęp 1px (działa przy każdej liczbie kolumn).
function OrderBar({
    order,
    statusTree,
    shippingMethods,
}: {
    order: Order;
    statusTree: StatusTree;
    shippingMethods: string[];
}) {
    return (
        <Card className="@container gap-0 overflow-hidden py-0">
            <div className="bg-border grid gap-px @3xl:grid-cols-3 [&>section]:bg-card">
                <StatusSection
                    orderId={order.id}
                    status={order.status}
                    since={order.status_changed_at}
                    placedAt={order.placed_at}
                    stock={order.stock_state}
                    warehouse={order.warehouse?.name ?? null}
                    statusTree={statusTree}
                />
                <PaymentSection order={order} />
                <ShippingSection
                    order={order}
                    suggestions={shippingMethods}
                />
            </div>
        </Card>
    );
}

// Boks pod produktami: informacje (klient, źródło), dokumenty, wiadomość klienta, notatka i pola dodatkowe.
function OrderInfoPanel({
    order,
    customFields,
}: {
    order: Order;
    customFields: CustomFieldDefinition[];
}) {
    return (
        // Na szerokim ekranie dwie kolumny: klient i dokumenty | wiadomość, notatka i pola dodatkowe.
        // Na wąskim sekcje jedna pod drugą.
        <Card className="@container gap-0 py-0">
            <div className="grid divide-y @2xl:grid-cols-2 @2xl:divide-x @2xl:divide-y-0">
                <div className="flex flex-col divide-y">
                    <InfoSection
                        order={order}
                        source={[SOURCE_LABELS[order.source], order.source_channel]
                            .filter(Boolean)
                            .join(" · ")}
                    />
                    <DocumentsSection wantsInvoice={order.wants_invoice} />
                </div>
                <div className="flex flex-col divide-y">
                    {order.customer_message && (
                        <PanelSection title="Wiadomość od klienta">
                            <p className="text-sm whitespace-pre-line">
                                {order.customer_message}
                            </p>
                        </PanelSection>
                    )}
                    <NotesSection order={order} />
                    <CustomFieldsSection
                        orderId={order.id}
                        fields={customFields}
                        values={order.custom_fields}
                    />
                </div>
            </div>
        </Card>
    );
}

function NotesSection({ order }: { order: Order }) {
    const update = useUpdateNotes(order.id);
    const saved = order.notes ?? "";
    // null - bez niezapisanych zmian, pole pokazuje notatkę z serwera.
    const [draft, setDraft] = useState<string | null>(null);
    const save = (event: React.FormEvent) => {
        event.preventDefault();
        update.mutate(
            { notes: draft ?? "" },
            { onSuccess: () => setDraft(null) },
        );
    };

    return (
        <PanelSection title={<label htmlFor="order-notes">Notatka</label>}>
            <form onSubmit={save} className="flex flex-col gap-2">
                <Textarea
                    id="order-notes"
                    value={draft ?? saved}
                    onChange={(e) => setDraft(e.target.value)}
                    rows={3}
                    placeholder="Widoczna tylko w panelu"
                />
                {draft !== null && draft !== saved && (
                    <div className="flex justify-end gap-2">
                        <Button
                            type="button"
                            variant="ghost"
                            onClick={() => setDraft(null)}
                        >
                            Anuluj
                        </Button>
                        <Button type="submit" disabled={update.isPending}>
                            Zapisz
                        </Button>
                    </div>
                )}
            </form>
        </PanelSection>
    );
}

// Historia statusów: od najnowszej zmiany, z autorem i notatką.
function HistoryCard({ changes }: { changes: StatusChange[] }) {
    // Wpisy bez zmiany statusu (np. z migracji „Opłacone” → status + płatność) pomijamy.
    const visible = changes
        .filter((entry) => entry.from_status?.name !== entry.to_status.name)
        .reverse();
    return (
        <Card>
            <CardHeader>
                <CardTitle>Historia</CardTitle>
            </CardHeader>
            <CardContent>
                <ol className="flex flex-col">
                    {visible.map((entry, index) => (
                        <li
                            key={entry.id}
                            className="relative flex gap-3 pb-4 last:pb-0"
                        >
                            {index < visible.length - 1 && (
                                <span
                                    className="bg-border absolute top-4 bottom-0 left-[3px] w-px"
                                    aria-hidden
                                />
                            )}
                            <span
                                className="bg-muted-foreground/40 mt-1.5 size-[7px] shrink-0 rounded-full"
                                aria-hidden
                            />
                            <div className="flex min-w-0 flex-1 flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 text-sm">
                                <div className="flex flex-wrap items-center gap-x-2">
                                    {entry.from_status ? (
                                        <>
                                            <span className="text-muted-foreground">
                                                Status
                                            </span>
                                            <OrderStatusBadge
                                                name={entry.from_status.name}
                                                color={entry.from_status.color}
                                                className="text-muted-foreground"
                                            />
                                            <span className="text-muted-foreground">
                                                →
                                            </span>
                                            <OrderStatusBadge
                                                name={entry.to_status.name}
                                                color={entry.to_status.color}
                                                className="font-medium"
                                            />
                                        </>
                                    ) : (
                                        <>
                                            <span>Złożono zamówienie</span>
                                            <OrderStatusBadge
                                                name={entry.to_status.name}
                                                color={entry.to_status.color}
                                                className="font-medium"
                                            />
                                        </>
                                    )}
                                </div>
                                <span className="text-muted-foreground text-xs whitespace-nowrap">
                                    {[entry.user_name, formatDate(entry.created_at)]
                                        .filter(Boolean)
                                        .join(" · ")}
                                </span>
                                {entry.note && (
                                    <p className="text-muted-foreground w-full">
                                        {entry.note}
                                    </p>
                                )}
                            </div>
                        </li>
                    ))}
                </ol>
            </CardContent>
        </Card>
    );
}
