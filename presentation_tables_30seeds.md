# Reproducible 30-seed policy comparisons

Seeds 0-29. vs Other% is the dollar/hour index (OtherStore = 100%).
Fulfill, ZeroRate, and ScalpShare describe primary retail allocation.

## Table 1: Individual attribution

| Policy | Scalp$/Hr | vs Other% | Fulfill | ZeroRate | ScalpShare | Units/Hr |
|---|---:|---:|---:|---:|---:|---:|
| 01_Baseline_No_Limit | 372.59 | 858.7 | 0.011 | 0.989 | 0.986 | 72.52 |
| 02_OtherStore_Sku2_Seq | 43.39 | 100.0 | 0.347 | 0.515 | 0.625 | 7.64 |
| 03_Random_Plus_Sku2 | 30.64 | 70.6 | 0.516 | 0.375 | 0.470 | 5.75 |
| 04_Waves_Plus_Sku2 | 35.95 | 82.9 | 0.282 | 0.600 | 0.691 | 6.45 |
| 05_Sku1_Seq | 20.73 | 47.8 | 0.527 | 0.285 | 0.477 | 3.75 |
| 06_TotQty2_Seq | 14.40 | 33.2 | 0.656 | 0.222 | 0.359 | 2.95 |
| 07_Coupon1_Only_Seq | 65.07 | 150.0 | 0.533 | 0.169 | 0.412 | 12.04 |
| Coupon1_Max2_Seq | 68.14 | 157.0 | 0.544 | 0.145 | 0.377 | 10.87 |
| 08_Coupon2_Only_Seq | 96.92 | 223.4 | 0.360 | 0.471 | 0.611 | 19.31 |
| 09_SpendCap270_Seq | 24.38 | 56.2 | 0.600 | 0.307 | 0.363 | 4.56 |
| 10_SpendCap240_Seq | 15.03 | 34.6 | 0.685 | 0.251 | 0.296 | 3.74 |
| 11_SpendCap180_Seq | 12.00 | 27.7 | 0.693 | 0.225 | 0.297 | 3.14 |
| 12_SpendCap180_Cool30_Seq | 6.77 | 15.6 | 0.709 | 0.199 | 0.284 | 1.47 |
| 13_SpendCap180_Coupon1_Seq | 8.45 | 19.5 | 0.601 | 0.104 | 0.330 | 1.29 |

## Table 2: Operational RAM menu

| Policy | Scalp$/Hr | vs Other% | Fulfill | ZeroRate | ScalpShare | Units/Hr |
|---|---:|---:|---:|---:|---:|---:|
| M1_Cap180_Coupon1_Seq_Cd30 (25%) | 6.94 | 16.0 | 0.604 | 0.097 | 0.327 | 1.06 |
| M2_Cap180_Sku2_Coupon1_Seq_Cd30 (25%) | 6.93 | 16.0 | 0.604 | 0.097 | 0.327 | 1.06 |
| M3_Cap180_Coupon1_Waves_Cd30 (20%) | 7.53 | 17.4 | 0.578 | 0.120 | 0.384 | 1.28 |
| M4_Cap180_Sku3_Waves_Cd30 (15%) | 7.02 | 16.2 | 0.688 | 0.213 | 0.306 | 1.40 |
| M5_Cap180_Sku2_Rand_Cd30 (15%) | 5.75 | 13.3 | 0.718 | 0.189 | 0.270 | 1.23 |
| COMBINED_RAM_MENU (50% Seq / 35% Wv / 15% Rd) | 7.04 | 16.2 | 0.636 | 0.130 | 0.325 | 1.18 |
