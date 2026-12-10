export type Recipe = {
  version_ids: string[];
  strategy: string;
  chunk_size: number;
  chunk_overlap: number;
  embedding_model: string;
  sparse_model: string;
};

export type VersionOption = {
  version_id: string; document_id: string; name: string; title?: string; version: string; status: string;
};
export type LabIndex = {
  index_config_id: string; collection_name: string; purpose: "production" | "experiment"; status: string;
  status_reason?: string; chunk_size: number; chunk_overlap: number; chunking_strategy: string;
  embedding_model: string; sparse_model: string; chunk_count: number; document_version_ids: string[];
};
export type Catalog = {
  active_index_config_id: string | null;
  indexes: LabIndex[];
  versions: VersionOption[];
  products: { product_id: string; name: string }[];
  choices: {
    chunk_sizes: number[]; chunk_overlaps: number[]; strategies: string[]; embedding_models: string[];
    sparse_models: string[]; llm_models: string[]; max_top_k: number;
    defaults: Omit<Recipe, "version_ids" | "strategy"> & { chunking_strategy: string };
  };
};
export type Passage = {
  node_id?: string | null; content: string; version_id: string; document_id: string;
  heading_path: string[]; page_start: number | null; page_end: number | null;
  score?: number | null; rank?: number; chunk_index?: number; token_count?: number;
  section_id?: string; used_as_context?: boolean;
};
export type Preview = {
  chunks: Passage[]; chunk_count: number;
  token_distribution: { tokens: number; count: number }[];
  table_warnings: { version_id: string; chunk_index: number; table_line: number; message: string }[];
};
export type SearchSettings = {
  index_config_id: string | null;
  mode: "hybrid" | "semantic" | "keyword";
  top_k: number;
  score_threshold: number | null;
  product_ids: string[] | null;
  document_ids: string[] | null;
  version_ids: string[] | null;
};
export type SearchResult = {
  chunks: Passage[]; retrieval_latency_ms: number; context_tokens: number;
};
export const modes = {
  retrieval_only: "Retrieval Only",
  direct_llm: "Direct LLM",
  fixed_rag: "Fixed RAG",
  agentic_rag: "Agentic RAG",
} as const;
export type RunMode = keyof typeof modes;
export type Trial = SearchSettings & { run_mode: RunMode; prompt: string; llm_model: string | null };
export type Run = {
  run_id: string; mode: RunMode; index_config_id: string | null; parameters: Record<string, unknown>;
  document_version_ids: string[]; results: Passage[]; answer: string | null; citations: {
    citation_id: string; status: string; link?: string | null; page_start?: number | null; version_id?: string;
  }[];
  tool_calls: { name: string; arguments?: Record<string, unknown>; effective_parameters?: unknown }[];
  latency: number; retrieval_latency_ms: number | null; context_tokens: number | null;
  token_usage: { prompt_tokens?: number; completion_tokens?: number } | null;
  notes: string; error: string | null;
};
export type ComparisonResult = { comparison_id: string; query: string; trials: Run[] };
export type SavedComparison = { comparison_id: string; query: string; created_at: string; trial_count: number };
