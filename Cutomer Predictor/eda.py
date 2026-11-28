from pathlib import Path

import pandas as pd


# Stage 1: load the data and audit its basic structure and quality.
data_path = Path(__file__).with_name("customer_booking.csv")
df = pd.read_csv(data_path, encoding="ISO-8859-1")

print("DATASET SHAPE (rows, columns)")
print(df.shape)

print("\nFIRST FIVE ROWS")
print(df.head())

print("\nCOLUMN TYPES AND NON-NULL COUNTS")
df.info()

print("\nMISSING VALUES BY COLUMN")
print(df.isna().sum().sort_values(ascending=False))

print("\nEXACT DUPLICATE ROWS")
print(df.duplicated().sum())

print("\nTARGET COUNTS")
target_counts = df["booking_complete"].value_counts().sort_index()
print(target_counts.rename(index={0: "Not completed", 1: "Completed"}))

print("\nTARGET PERCENTAGES")
target_percentages = df["booking_complete"].value_counts(normalize=True).sort_index() * 100
print(target_percentages.rename(index={0: "Not completed", 1: "Completed"}).round(2))

print("\nWEEKDAY VALUES AS STORED IN THE FILE")
print(df["flight_day"].value_counts(dropna=False))

print("\nNUMERIC AND CATEGORICAL SUMMARY")
print(df.describe(include="all").transpose())


# Stage 2: compare booking completion rates across individual features.
# These are descriptive comparisons, not proof that a feature causes a booking.
def show_booking_rate(data, feature, minimum_rows=0, top_n=None):
    """Print each group's size and its percentage of completed bookings."""
    summary = (
        data.groupby(feature, observed=True)["booking_complete"]
        .agg(records="size", completed="sum", completion_rate="mean")
    )
    summary["completion_rate"] = (summary["completion_rate"] * 100).round(2)
    summary = summary[summary["records"] >= minimum_rows]
    summary = summary.sort_values("records", ascending=False)

    if top_n is not None:
        summary = summary.head(top_n)

    print(f"\nBooking completion by {feature}")
    print(summary.to_string())


print("\nSTAGE 2: BOOKING COMPLETION BY FEATURE")

# Start with categories that have only a few possible values.
for column in ["sales_channel", "trip_type", "flight_day"]:
    show_booking_rate(df, column)

# Service-selection flags are already coded as 0/1.
for column in [
    "wants_extra_baggage",
    "wants_preferred_seat",
    "wants_in_flight_meals",
]:
    show_booking_rate(df, column)

# Bin numeric features into understandable ranges for comparison.
# The original numeric columns stay unchanged; these are EDA-only groupings.
df["purchase_lead_band"] = pd.cut(
    df["purchase_lead"],
    bins=[-1, 7, 30, 90, 180, float("inf")],
    labels=["0-7 days", "8-30 days", "31-90 days", "91-180 days", "181+ days"],
)
df["length_of_stay_band"] = pd.cut(
    df["length_of_stay"],
    bins=[-1, 3, 7, 14, 30, float("inf")],
    labels=["0-3 days", "4-7 days", "8-14 days", "15-30 days", "31+ days"],
)
df["departure_time_band"] = pd.cut(
    df["flight_hour"],
    bins=[-1, 5, 11, 17, 23],
    labels=["Night (00-05)", "Morning (06-11)", "Afternoon (12-17)", "Evening (18-23)"],
)

for column in ["purchase_lead_band", "length_of_stay_band", "departure_time_band"]:
    show_booking_rate(df, column)

# Route and origin have many categories. Show only the most frequent groups
# first; we will handle rare-category strategy in a later preparation stage.
show_booking_rate(df, "booking_origin", minimum_rows=100, top_n=15)
show_booking_rate(df, "route", minimum_rows=100, top_n=15)


# Stage 3: investigate duplicate records and unusually large values.
# We inspect these cases before deciding whether to remove or change anything.
print("\nSTAGE 3: DUPLICATE AND EXTREME-VALUE REVIEW")

original_feature_columns = [
    "num_passengers",
    "sales_channel",
    "trip_type",
    "purchase_lead",
    "length_of_stay",
    "flight_hour",
    "flight_day",
    "route",
    "booking_origin",
    "wants_extra_baggage",
    "wants_preferred_seat",
    "wants_in_flight_meals",
    "flight_duration",
]

# Rows with the same inputs but different target outcomes need special review.
target_variants = (
    df.groupby(original_feature_columns, observed=True)["booking_complete"]
    .nunique()
)
conflicting_groups = target_variants[target_variants > 1]
feature_group_sizes = df.groupby(original_feature_columns, observed=True).size()
print("\nFEATURE-IDENTICAL GROUPS WITH DIFFERENT TARGET LABELS")
print(f"Number of conflicting groups: {len(conflicting_groups)}")
print(
    "Rows across those groups: "
    f"{int(feature_group_sizes.reindex(conflicting_groups.index).sum())}"
)

# Exact duplicates can be repeated observations; this shows their target mix.
duplicate_rows = df[df.duplicated(keep=False)]
print("\nTARGET COUNTS AMONG ROWS THAT APPEAR IN AN EXACT DUPLICATE GROUP")
print(duplicate_rows["booking_complete"].value_counts().sort_index())

# Inspect long tails using quantiles and clear thresholds rather than deleting
# values just because they are unusually large.
for column in ["purchase_lead", "length_of_stay"]:
    print(f"\n{column}: distribution and tail checks")
    print(df[column].quantile([0.50, 0.90, 0.95, 0.99, 1.00]).to_string())
    print(f"Values greater than 180: {(df[column] > 180).sum()}")
    print(f"Values greater than 365: {(df[column] > 365).sum()}")
    print(f"Zero values: {(df[column] == 0).sum()}")


# Stage 4: measure how sparse the high-cardinality categories are.
# This informs encoding choices; it does not remove or combine categories.
print("\nSTAGE 4: ROUTE AND ORIGIN CATEGORY FREQUENCIES")

def summarize_category_frequency(data, column, rare_cutoffs=(10, 50, 100)):
    """Summarize category support and aggregate completion for rare groups."""
    category_counts = data[column].value_counts(dropna=False)
    print(f"\n{column}: {len(category_counts)} distinct categories")
    print("Records per category quantiles:")
    print(category_counts.quantile([0.00, 0.25, 0.50, 0.75, 0.90, 1.00]).to_string())

    for cutoff in rare_cutoffs:
        rare_categories = category_counts[category_counts < cutoff].index
        rare_mask = data[column].isin(rare_categories)
        rare_rows = int(rare_mask.sum())
        print(
            f"Categories with fewer than {cutoff} records: "
            f"{len(rare_categories)}; rows in those categories: {rare_rows} "
            f"({rare_rows / len(data) * 100:.2f}% of dataset)"
        )

    category_summary = (
        data.groupby(column, observed=True)["booking_complete"]
        .agg(records="size", completed="sum", completion_rate="mean")
        .sort_values("records", ascending=False)
    )
    category_summary["completion_rate"] = (
        category_summary["completion_rate"] * 100
    ).round(2)
    print("\nMost frequent categories:")
    print(category_summary.head(10).to_string())

    rare_mask = data[column].map(category_counts) < 20
    if rare_mask.any():
        rare_rate = data.loc[rare_mask, "booking_complete"].mean() * 100
        common_rate = data.loc[~rare_mask, "booking_complete"].mean() * 100
        print(f"\nCompletion rate in categories with <20 records: {rare_rate:.2f}%")
        print(f"Completion rate in categories with >=20 records: {common_rate:.2f}%")


summarize_category_frequency(df, "route")
summarize_category_frequency(df, "booking_origin")


# Stage 5: inspect relationships between predictors.
# This helps identify overlapping signals and combinations worth checking later.
print("\nSTAGE 5: RELATIONSHIPS BETWEEN FEATURES")

# Check whether route and flight duration carry overlapping information.
route_profile = df.groupby("route", observed=True).agg(
    records=("route", "size"),
    distinct_durations=("flight_duration", "nunique"),
    distinct_origins=("booking_origin", "nunique"),
)
print("\nNumber of distinct flight durations observed within each route")
print(route_profile["distinct_durations"].value_counts().sort_index().to_string())
print(
    "Routes associated with more than one duration: "
    f"{(route_profile['distinct_durations'] > 1).sum()} of {len(route_profile)}"
)

print("\nNumber of distinct booking origins observed within each route")
print(route_profile["distinct_origins"].describe().to_string())

# Compare channel and trip type together, because one-feature-at-a-time rates
# can hide the way two features combine. Counts remain visible for context.
channel_trip_summary = (
    df.groupby(["sales_channel", "trip_type"], observed=True)["booking_complete"]
    .agg(records="size", completed="sum", completion_rate="mean")
)
channel_trip_summary["completion_rate"] = (
    channel_trip_summary["completion_rate"] * 100
).round(2)
print("\nBooking completion by sales channel and trip type")
print(channel_trip_summary.to_string())

# Service selections may co-occur, so inspect the two most common selections.
print("\nExtra baggage and preferred-seat selection counts")
print(
    pd.crosstab(
        df["wants_extra_baggage"],
        df["wants_preferred_seat"],
        rownames=["wants_extra_baggage"],
        colnames=["wants_preferred_seat"],
    ).to_string()
)


# Stage 6: document candidate feature preparation for review.
# This is a plan only: it does not transform the model input or train a model.
print("\nSTAGE 6: PROPOSED FEATURE-PREPARATION PLAN")

feature_plan = pd.DataFrame(
    [
        ("booking_complete", "Target", "Keep as 0/1 outcome; never use as an input feature."),
        ("num_passengers", "Numeric", "Keep numeric; inspect whether a simple band adds interpretability."),
        ("purchase_lead", "Numeric", "Keep numeric; consider testing a capped/log or banded version because of the long tail."),
        ("length_of_stay", "Numeric", "Keep numeric; investigate extreme values before choosing a transformation."),
        ("flight_hour", "Time feature", "Keep hour; compare numeric, time-band, and cyclical representations."),
        ("flight_day", "Categorical cyclical", "Keep original weekday labels; compare one-hot and cyclical representations."),
        ("flight_duration", "Numeric", "Keep for now and evaluate alongside route, although they overlap in this dataset."),
        ("sales_channel", "Low-cardinality category", "Encode as a category; verify consistent values."),
        ("trip_type", "Low-cardinality category", "Keep and encode; retain rare groups initially and track their sample sizes."),
        ("route", "High-cardinality category", "Keep distinct initially; choose an encoding strategy and evaluate rare-route behavior."),
        ("booking_origin", "High-cardinality category", "Keep; compare encoding approaches and avoid using target-derived statistics without leakage-safe validation."),
        ("wants_extra_baggage", "Binary flag", "Keep as 0/1, after confirming it is available at the prediction point."),
        ("wants_preferred_seat", "Binary flag", "Keep as 0/1, after confirming it is available at the prediction point."),
        ("wants_in_flight_meals", "Binary flag", "Keep as 0/1, after confirming it is available at the prediction point."),
    ],
    columns=["column", "feature_role", "preparation_to_test"],
)
print(feature_plan.to_string(index=False))

print("\nPROPOSED MODEL COMPARISON SCENARIOS")
model_scenarios = pd.DataFrame(
    [
        (
            "Assignment model",
            "All available input features, including service-choice flags",
            "Meet the task brief: evaluate prediction and interpret variable contributions.",
        ),
        (
            "Timing-aware comparison",
            "Same features, excluding baggage, preferred-seat, and meal flags",
            "Measure how much predictive performance changes without these booking choices.",
        ),
    ],
    columns=["scenario", "candidate_inputs", "question_answered"],
)
print(model_scenarios.to_string(index=False))
print(
    "Compare both scenarios on the same data splits and evaluation metrics. "
    "Treat the second scenario as a sensitivity analysis until the prediction "
    "moment is confirmed."
)


# Stage 7: compare numeric feature distributions and completion rates.
# Quantile groups contain roughly similar numbers of rows and help reveal
# non-linear patterns; the cut points are exploratory, not final model features.
print("\nSTAGE 7: NUMERIC FEATURE DISTRIBUTIONS BY QUANTILE")

numeric_features = [
    "num_passengers",
    "purchase_lead",
    "length_of_stay",
    "flight_hour",
    "flight_duration",
]

for column in numeric_features:
    print(f"\n{column}: key percentiles")
    print(df[column].quantile([0.00, 0.25, 0.50, 0.75, 0.90, 0.99, 1.00]).to_string())

    quantile_groups = pd.qcut(df[column], q=5, duplicates="drop")
    quantile_summary = (
        df.groupby(quantile_groups, observed=True)["booking_complete"]
        .agg(records="size", completed="sum", completion_rate="mean")
    )
    quantile_summary["completion_rate"] = (
        quantile_summary["completion_rate"] * 100
    ).round(2)
    print("Completion rate across value ranges (quantile bins):")
    print(quantile_summary.to_string())
