"""Header aliases for each billing format (design section 7.1).

Matching ignores case. The first alias with a non-empty value wins. Checked on
2026-12-10 against the AWS CUR 2.0 data dictionary; FOCUS 1.3 renames
`ProviderName` to `ServiceProviderName`, so both are accepted.
"""

ALIASES: dict[str, dict[str, list[str]]] = {
    "aws_cur_legacy": {
        "usage_start": ["lineItem/UsageStartDate"],
        "usage_end": ["lineItem/UsageEndDate"],
        "account_id": ["lineItem/UsageAccountId"],
        "service": ["lineItem/ProductCode"],
        "usage_type": ["lineItem/UsageType"],
        "resource_id": ["lineItem/ResourceId"],
        "region": ["product/region", "product/regionCode"],
        "quantity": ["lineItem/UsageAmount"],
        "unit": ["pricing/unit"],
        "cost": ["lineItem/UnblendedCost"],
        "currency": ["lineItem/CurrencyCode"],
        "charge_type": ["lineItem/LineItemType"],
    },
    "aws_cur2": {
        "usage_start": ["line_item_usage_start_date"],
        "usage_end": ["line_item_usage_end_date"],
        "account_id": ["line_item_usage_account_id"],
        "service": ["line_item_product_code"],
        "usage_type": ["line_item_usage_type"],
        "resource_id": ["line_item_resource_id"],
        "region": ["product_region_code", "product_region"],
        "quantity": ["line_item_usage_amount"],
        "unit": ["pricing_unit"],
        "cost": ["line_item_unblended_cost"],
        "currency": ["line_item_currency_code"],
        "charge_type": ["line_item_line_item_type"],
        "tags": ["resource_tags"],
    },
    "focus": {
        "provider": ["ServiceProviderName", "ProviderName"],
        "usage_start": ["ChargePeriodStart"],
        "usage_end": ["ChargePeriodEnd"],
        "account_id": ["SubAccountId"],
        "service": ["ServiceName"],
        "usage_type": ["x_UsageType", "SkuPriceId", "ChargeDescription"],
        "resource_id": ["ResourceId"],
        "region": ["RegionId"],
        "quantity": ["ConsumedQuantity"],
        "unit": ["ConsumedUnit"],
        "cost": ["BilledCost"],
        "currency": ["BillingCurrency"],
        "charge_type": ["ChargeCategory"],
        "tags": ["Tags"],
    },
    "azure_export": {
        "usage_start": ["Date", "UsageDate"],
        "account_id": ["SubscriptionId", "SubscriptionGuid"],
        "service": ["MeterCategory", "ConsumedService"],
        "meter_sub_category": ["MeterSubCategory"],
        "meter_name": ["MeterName"],
        "resource_id": ["ResourceId", "InstanceId"],
        "region": ["ResourceLocation"],
        "quantity": ["Quantity"],
        "unit": ["UnitOfMeasure"],
        "cost": ["CostInBillingCurrency", "PreTaxCost", "Cost"],
        "currency": ["BillingCurrency", "BillingCurrencyCode", "Currency"],
        "charge_type": ["ChargeType"],
        "tags": ["Tags"],
    },
}

AZURE_COST_COLUMNS = {"costinbillingcurrency", "pretaxcost", "cost"}
FOCUS_PROVIDERS = {"aws": "aws", "amazon web services": "aws", "microsoft": "azure"}
LEGACY_TAG_PREFIX = "resourcetags/user:"
