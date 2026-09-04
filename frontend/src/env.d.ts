/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string
  readonly VITE_LOCAL_AUTO_AUTH?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
