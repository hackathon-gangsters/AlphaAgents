const rawBaseUrl = import.meta.env.VITE_API_BASE_URL as string | undefined
const rawUseMock = import.meta.env.VITE_USE_MOCK_API as string | undefined
const rawRuntimeUrl = import.meta.env.VITE_RUNTIME_API_URL as string | undefined

const parseBool = (value: string | undefined, defaultValue: boolean): boolean => {
  if (!value) return defaultValue
  return value.toLowerCase() === 'true'
}

export const env = {
  apiBaseUrl: rawBaseUrl ?? 'http://localhost:8000',
  useMockApi: parseBool(rawUseMock, true),
  // Agent runtime service (admin panel: job list + live trace stream).
  runtimeApiBaseUrl: rawRuntimeUrl ?? 'http://localhost:8100',
}
