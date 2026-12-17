import request from '@/utils/request'

export function getMultiAgent () {
  return request({ url: '/api/multi-agent', method: 'get' })
}

export function decideIdea (id, approve) {
  // Starting a simulation waits for the trading worker.
  return request({ url: `/api/multi-agent/ideas/${id}/decision`, method: 'post', data: { approve }, timeout: 60000 })
}
