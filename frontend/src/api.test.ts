import { describe, expect, it } from 'vitest'
import { duration, percentage, statusLabel } from './api'

describe('Monitoring presentation', () => {
  it('distinguishes absent monitoring data from confirmed downtime', () => {
    expect(percentage(null)).toBe('—')
    expect(percentage(0)).toBe('0.00%')
    expect(percentage(99.995)).toBe('100.00%')
  })
  it('reports durations and status without depending on color', () => {
    expect(duration(59)).toBe('59s')
    expect(duration(125)).toBe('2m 5s')
    expect(duration(3660)).toBe('1h 1m')
    expect(statusLabel.down).toBe('Down')
    expect(statusLabel.unknown).toBe('Pending')
  })
})
