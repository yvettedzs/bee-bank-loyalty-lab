# data/raw: SYNTHETIC DATA

Every file in this folder is synthetic, produced by `python -m data_gen.generate`
with a fixed seed. Bee Bank, BeeEuro (BE€) and all partners are fictional.
Every Parquet file carries the metadata tag `synthetic_data=true`.
Amounts are DECIMAL(12,2) in EUR / BE€ (1 BE€ = €1).
