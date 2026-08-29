import ReactECharts from 'echarts-for-react'

import type { DemoArtifact } from '@/features/workflow-demo/types'

export function DemoArtifactView({ artifact }: { artifact: DemoArtifact }) {
  if (artifact.kind === 'text') {
    return (
      <section className="demo-detail-section">
        <h3>{artifact.title}</h3>
        <p className="demo-artifact-copy">{artifact.body}</p>
      </section>
    )
  }

  if (artifact.kind === 'metrics') {
    return (
      <section className="demo-detail-section">
        <h3>{artifact.title}</h3>
        <dl className="demo-metric-grid">
          {artifact.items.map((item) => (
            <div key={item.label}>
              <dt>{item.label}</dt>
              <dd>{item.value}</dd>
            </div>
          ))}
        </dl>
      </section>
    )
  }

  if (artifact.kind === 'table') {
    return (
      <section className="demo-detail-section">
        <h3>{artifact.title}</h3>
        <div className="demo-table-wrap">
          <table className="demo-table">
            <thead>
              <tr>{artifact.columns.map((column) => <th key={column}>{column}</th>)}</tr>
            </thead>
            <tbody>
              {artifact.rows.map((row) => (
                <tr key={row.join('|')}>
                  {row.map((cell, index) => <td key={`${cell}-${index}`}>{cell}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    )
  }

  if (artifact.kind === 'code') {
    return (
      <section className="demo-detail-section">
        <div className="demo-section-heading">
          <h3>{artifact.title}</h3>
          <span>{artifact.language}</span>
        </div>
        <pre className="demo-code"><code>{artifact.code}</code></pre>
      </section>
    )
  }

  return (
    <section className="demo-detail-section">
      <div className="demo-section-heading">
        <h3>{artifact.title}</h3>
        <span>{artifact.unit}</span>
      </div>
      <ReactECharts
        className="demo-chart"
        option={{
          animationDuration: 400,
          grid: { left: 38, right: 18, top: 18, bottom: 34 },
          tooltip: { trigger: 'axis' },
          xAxis: {
            type: 'category',
            data: artifact.labels,
            axisLine: { lineStyle: { color: '#dadce0' } },
            axisLabel: { color: '#5f6368' },
          },
          yAxis: {
            type: 'value',
            axisLine: { show: false },
            splitLine: { lineStyle: { color: '#edf0f2' } },
            axisLabel: { color: '#5f6368', formatter: `{value} ${artifact.unit}` },
          },
          series: [
            {
              type: 'line',
              data: artifact.values,
              smooth: true,
              symbol: 'circle',
              symbolSize: 6,
              lineStyle: { color: '#1a73e8', width: 3 },
              itemStyle: { color: '#1a73e8' },
              areaStyle: { color: 'rgba(26, 115, 232, 0.10)' },
            },
          ],
        }}
        opts={{ renderer: 'svg' }}
      />
    </section>
  )
}
