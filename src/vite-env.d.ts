/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Origin of the SPIN & SPEAK API, e.g. https://api.example.com. Unset = guest/demo mode. */
  readonly VITE_API_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
