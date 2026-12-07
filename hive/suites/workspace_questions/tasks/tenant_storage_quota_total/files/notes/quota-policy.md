# Storage quota policy

How the storage quota of a tenant is worked out.

1. If the tenant has a section in `quotas/tenant-overrides.ini` that sets a storage limit, that
   limit is the tenant's quota. A storage limit is written either as `storage_gb` or as
   `storage_tb`; storage is counted in decimal units, so 1 TB = 1000 GB.
2. Otherwise the quota is the `storage_gb` of the tenant's tier in `quotas/tiers.ini` (and a
   tier that doesn't set `storage_gb` gets the value from `[DEFAULT]`). An override section that
   changes only other limits, such as seats, leaves the storage quota at the tier value.
3. Suspended tenants keep their quota: their data is retained while the account is on hold.
4. Closed tenants have no quota. Their data is deleted 30 days after closing, and they are left
   out of capacity planning.
5. An override for a tenant id that does not appear in `tenants/tenants.csv` is stale and
   has no effect.
