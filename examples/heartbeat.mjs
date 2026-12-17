const url = process.env.UPTIMEGUARD_HEARTBEAT_URL
if (!url) throw new Error('Set UPTIMEGUARD_HEARTBEAT_URL')
const response = await fetch(url, { method: 'POST', signal: AbortSignal.timeout(10000) })
if (response.status !== 204) throw new Error(`Heartbeat failed (${response.status})`)
