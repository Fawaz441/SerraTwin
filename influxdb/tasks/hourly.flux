option task = {name: "hourly_averages", every: __HOUR__, offset: 5s}

from(bucket: "greenhouse")
    |> range(start: -__HOUR__)
    |> filter(fn: (r) => r._measurement == "climate" or r._measurement == "soil" or r._measurement == "weather")
    |> aggregateWindow(every: __HOUR__, fn: mean, createEmpty: false)
    |> to(bucket: "greenhouse_history")
