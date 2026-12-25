option task = {name: "daily_water", every: __DAY__, offset: 5s}

from(bucket: "greenhouse")
    |> range(start: -__DAY__)
    |> filter(fn: (r) => r._measurement == "water" and r._field == "liters_total")
    |> difference(nonNegative: true)
    |> aggregateWindow(every: __DAY__, fn: sum, createEmpty: false)
    |> set(key: "_measurement", value: "daily_water")
    |> set(key: "_field", value: "liters")
    |> to(bucket: "greenhouse_history")
