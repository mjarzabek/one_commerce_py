import { createBrowserRouter, Navigate } from "react-router"

import { RequireAccess, RequireAuth } from "@/components/guards"
import AppLayout from "@/layouts/app-layout"
import AuthLayout from "@/layouts/auth-layout"
import Login from "@/pages/auth/login"
import ChatIndex from "@/pages/chat"
import ComingSoon from "@/pages/core/coming-soon"
import Dashboard from "@/pages/core/dashboard"
import InventoryBundles from "@/pages/core/inventory/bundles"
import InventoryProductEdit from "@/pages/core/inventory/products/edit"
import InventoryProducts from "@/pages/core/inventory/products"
import InventoryProductNew from "@/pages/core/inventory/products/new"
import InventoryVariantEdit from "@/pages/core/inventory/variants/edit"
import InventoryVariantNew from "@/pages/core/inventory/variants/new"
import InventorySettingsCatalogs from "@/pages/core/inventory/settings/catalogs"
import InventorySettingsCategories from "@/pages/core/inventory/settings/categories"
import InventorySettingsGeneral from "@/pages/core/inventory/settings/general"
import InventorySettingsPrices from "@/pages/core/inventory/settings/prices"
import InventorySettingsWarehouses from "@/pages/core/inventory/settings/warehouses"
import NotFound from "@/pages/core/not-found"
import LiveIndex from "@/pages/live"
import MultichannelIndex from "@/pages/multichannel"

const ordersHome = (
  <RequireAccess section="orders">
    <ComingSoon title="Zamówienia" stage="orders" />
  </RequireAccess>
)

// Mapa ekranów (w Railsach: config/routes/*.rb + `render inertia: "…"` w kontrolerach).
export const router = createBrowserRouter([
  {
    element: <AuthLayout />,
    children: [{ path: "/login", element: <Login /> }],
  },
  {
    element: <RequireAuth />,
    children: [
      {
        element: <AppLayout />,
        children: [
          { index: true, element: <Dashboard /> },

          // Zamówienia (panel przy Live lub MultiChannel)
          {
            path: "orders",
            element: <RequireAccess module="orders" />,
            children: [
              {
                path: "settings/*",
                element: (
                  <RequireAccess section="orders_settings">
                    <ComingSoon title="Ustawienia zamówień" stage="orders" />
                  </RequireAccess>
                ),
              },
              { index: true, element: ordersHome },
              { path: "*", element: ordersHome },
            ],
          },

          // Produkty
          {
            path: "inventory",
            element: <RequireAccess module="orders" />,
            children: [
              {
                path: "settings",
                element: <RequireAccess section="inventory_settings" />,
                children: [
                  { index: true, element: <Navigate to="general" replace /> },
                  { path: "general", element: <InventorySettingsGeneral /> },
                  { path: "catalogs", element: <InventorySettingsCatalogs /> },
                  { path: "warehouses", element: <InventorySettingsWarehouses /> },
                  { path: "prices", element: <InventorySettingsPrices /> },
                  { path: "categories", element: <InventorySettingsCategories /> },
                  { path: "*", element: <NotFound /> },
                ],
              },
              {
                element: <RequireAccess section="inventory" />,
                children: [
                  { index: true, element: <InventoryProducts /> },
                  { path: "bundles", element: <InventoryBundles /> },
                  { path: "products/new", element: <InventoryProductNew /> },
                  { path: "products/:id/edit", element: <InventoryProductEdit /> },
                  { path: "products/:id/variants/new", element: <InventoryVariantNew /> },
                  { path: "variants/:id/edit", element: <InventoryVariantEdit /> },
                  { path: "*", element: <NotFound /> },
                ],
              },
            ],
          },

          // Ustawienia konta (tylko właściciel)
          {
            path: "settings/users",
            element: (
              <RequireAccess owner>
                <ComingSoon title="Użytkownicy" stage="accounts - zarządzanie osobami" />
              </RequireAccess>
            ),
          },

          // Moduły
          {
            path: "live",
            element: (
              <RequireAccess module="live" section="live">
                <LiveIndex />
              </RequireAccess>
            ),
          },
          {
            path: "multichannel",
            element: (
              <RequireAccess module="multichannel" section="multichannel">
                <MultichannelIndex />
              </RequireAccess>
            ),
          },
          {
            path: "chat",
            element: (
              <RequireAccess module="chat" section="chat">
                <ChatIndex />
              </RequireAccess>
            ),
          },

          { path: "*", element: <NotFound /> },
        ],
      },
    ],
  },
])
