/**
 * Harmonic Pattern & Monte Carlo Quant Chart Drawer
 * Pure native coordinates { time, price } renderer for TradingView / Lightweight Charts.
 * Zero pixel math. Zero decorative lines. 100% mathematical precision.
 */

// 1. drawPattern(): Renders X-A-B-C-D pattern and diagonal Fibonacci lines natively
export function drawPattern(chart, xabcdPoints, fibLines, LineStyle) {
  if (!chart || !xabcdPoints || xabcdPoints.length !== 5) return [];

  const createdSeries = [];

  // Helper for line series with contiguous interpolation
  const addSeries = (data, color, lineStyle = LineStyle.Solid, lineWidth = 2) => {
    try {
      const series = chart.addLineSeries({
        color,
        lineWidth,
        lineStyle,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
      });
      series.setData(data);
      createdSeries.push(series);
    } catch (e) {
      console.warn("Series render skip:", e);
    }
  };

  // Connect X-A, A-B, B-C, C-D
  for (let i = 0; i < 4; i++) {
    addSeries(
      [
        { time: xabcdPoints[i].time, price: xabcdPoints[i].price },
        { time: xabcdPoints[i + 1].time, price: xabcdPoints[i + 1].price },
      ],
      "#f59e0b",
      LineStyle.Solid,
      2
    );
  }

  // Draw Fibonacci Diagonal Lines (X-C, A-D, X-D)
  if (fibLines && Array.isArray(fibLines)) {
    fibLines.forEach((fib) => {
      if (fib.points && fib.points.length === 2) {
        addSeries(
          [
            { time: fib.points[0].time, price: fib.points[0].price },
            { time: fib.points[1].time, price: fib.points[1].price },
          ],
          fib.color || "#38bdf8",
          LineStyle.Dashed,
          1
        );
      }
    });
  }

  return createdSeries;
}

// 2. drawMonteCarloProjection(): Renders Monte Carlo P50 median curve into future bars
export function drawMonteCarloProjection(chart, monteCarloLine, LineStyle) {
  if (!chart || !monteCarloLine || monteCarloLine.length < 2) return null;

  try {
    const mcSeries = chart.addLineSeries({
      color: "#eab308",
      lineWidth: 3,
      lineStyle: LineStyle.Dashed,
      priceLineVisible: true,
      lastValueVisible: true,
      title: "Monte P50",
    });
    mcSeries.setData(monteCarloLine);
    return mcSeries;
  } catch (e) {
    console.warn("Monte Carlo render skip:", e);
    return null;
  }
}
