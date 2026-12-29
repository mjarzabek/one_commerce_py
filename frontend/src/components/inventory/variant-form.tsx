import { PricesPanel } from "@/components/inventory/prices-panel"
import { ProductImagesCard } from "@/components/inventory/product-images"
import {
  ProductBasicsCard,
  ProductDescriptionsCard,
  ProductDimensionsCard,
  ProductParametersCard,
  useProductForm,
  type ProductFormState,
} from "@/components/inventory/product-form"
import type { ProductImage, StockInputs, VariantForm } from "@/components/inventory/types"

// Formularz wariantu - ten sam co produktu (dane, treści, VAT, ceny, stan), zapisywany pod adresem wariantu.
export function useVariantForm({ variant, parent }: Pick<VariantForm, "variant" | "parent">, stock: StockInputs = {}) {
  return useProductForm(variant, stock, { kind: "variant", parentId: parent.id })
}

// Zakładka „Karta wariantu”: dane, zdjęcia (własne + produktu), opisy, parametry i wymiary z dziedziczeniem.
export function VariantContent({ state, images = [], ...props }: { state: ProductFormState; images?: ProductImage[] } & VariantForm) {
  const { variant, parent, inherited } = props
  return (
    <>
      <ProductBasicsCard state={state} product={variant} categories={props.categories} parent={parent} inherited={inherited} />
      <ProductImagesCard productId={variant.id} images={images} inherited={inherited.images} />
      <ProductDescriptionsCard state={state} inherited={inherited} />
      <ProductParametersCard state={state} inherited={inherited} />
      <ProductDimensionsCard state={state} inherited={inherited} />
    </>
  )
}

// Ceny i VAT wariantu (VAT domyślnie jak produkt główny).
export function VariantPrices({ state, price_groups, tax_rates, inherited }: { state: ProductFormState } & Pick<VariantForm, "price_groups" | "tax_rates" | "inherited">) {
  return (
    <PricesPanel
      priceGroups={price_groups}
      value={state.data.prices}
      onChange={(prices) => state.setField("prices", prices)}
      errors={state.errors}
      taxRate={{ value: state.data.tax_rate, options: tax_rates, onChange: (value) => state.setField("tax_rate", value), inherited: String(inherited.tax_rate ?? "") }}
    />
  )
}
