export type StageName =
  | "ideas"
  | "overview"
  | "characters"
  | "outline"
  | "chapters"
  | "proofread"
  | "publish";

export type StageStatus =
  | "locked"
  | "ready"
  | "generating"
  | "review"
  | "approved"
  | "failed";

export interface StageState {
  name: StageName;
  status: StageStatus;
  revision: number;
  updated_at: string;
  approved_at: string;
  error: string;
}

export interface QuestionOption {
  label: string;
  description: string;
}

export interface Question {
  id: string;
  header: string;
  question: string;
  options: QuestionOption[];
  multiple: boolean;
  context: string;
}

export interface StoryBrief {
  title: string;
  premise: string;
  genres: string[];
  themes: string[];
  setting: string;
  time_period: string;
  tone: string;
  pov: string;
  tense: string;
  audience: string;
  target_words: number;
  chapter_count: number;
  must_include: string[];
  avoid: string[];
  extra_notes: string;
}

export interface WritingStyle {
  voice: string;
  sentence_rhythm: string;
  dialogue_style: string;
  imagery: string;
  pacing: string;
  banned_devices: string[];
  sample_paragraph: string;
}

export interface StoryOverview {
  title: string;
  logline: string;
  synopsis: string;
  narrative_structure: string;
  style: WritingStyle;
  themes: string[];
  setting: string;
  central_conflict: string;
  stakes: string;
  ending_direction: string;
}

export interface NegativeList {
  words: string[];
  phrases: string[];
  styles: string[];
  notes: string;
}

export interface ReferenceSample {
  id: string;
  scenario: string;
  text: string;
  notes: string;
  created_at: string;
}

export interface WritingGuidance {
  negative: NegativeList;
  reference_samples: ReferenceSample[];
  updated_at: string;
  revision: number;
}

export interface Relationship {
  target: string;
  nature: string;
  tension: string;
}

export type CharacterRole = "protagonist" | "antagonist" | "supporting" | "minor";

export interface Character {
  id: string;
  name: string;
  role: CharacterRole | string;
  age: string;
  pronouns: string;
  appearance: string;
  personality: string;
  background: string;
  want: string;
  need: string;
  wound: string;
  arc: string;
  voice: string;
  relationships: Relationship[];
  secrets: string;
  notes: string;
}

export interface CharacterBundle {
  characters: Character[];
  cast_notes: string;
  relationship_notes: string;
}

export interface ActPlan {
  number: number;
  title: string;
  purpose: string;
  summary: string;
  chapter_numbers: number[];
}

export interface ChapterPlan {
  number: number;
  title: string;
  act: number;
  summary: string;
  purpose: string;
  beats: string[];
  pov: string;
  setting: string;
  characters: string[];
  conflict: string;
  turn: string;
  target_words: number;
  plants: string[];
  payoffs: string[];
}

export interface ForeshadowingItem {
  id: string;
  label: string;
  planted_chapter: number;
  payoff_chapter: number;
  status: string;
  notes: string;
}

export interface Storyline {
  id: string;
  name: string;
  summary: string;
  chapter_numbers: number[];
}

export interface OutlineBundle {
  acts: ActPlan[];
  chapters: ChapterPlan[];
  storylines: Storyline[];
  foreshadowing: ForeshadowingItem[];
  total_target_words: number;
}

export type ExportFormat = "txt" | "pdf" | "epub";

export type ChapterStatus = "planned" | "drafted" | "proofread" | "approved";

export interface ChapterMeta {
  number: number;
  title: string;
  status: ChapterStatus;
  word_count: number;
  revision: number;
  updated_at: string;
  proofread_accepted: boolean;
}

export interface ChapterDraft {
  number: number;
  title: string;
  text: string;
  summary: string;
  continuity_facts: string[];
  character_states: string[];
  planted: string[];
  paid_off: string[];
  word_count: number;
  status: ChapterStatus;
  revision: number;
  updated_at: string;
  warnings: string[];
}

export interface ProofreadIssue {
  id: string;
  category: string;
  severity: string;
  location: string;
  description: string;
  suggestion: string;
}

export interface ProofreadResult {
  chapter_number: number;
  revised_text: string;
  issues: ProofreadIssue[];
  change_summary: string;
  accepted: boolean;
  revision: number;
  created_at: string;
}

export interface AuditIssue extends ProofreadIssue {
  chapter_number: number;
}

export interface ConsistencyAudit {
  summary: string;
  issues: AuditIssue[];
}

export interface ExportRecord {
  format: "txt" | "pdf" | "epub";
  filename: string;
  size_bytes: number;
  created_at: string;
}

export interface ProjectState {
  schema_version: number;
  id: string;
  title: string;
  language: "zh-CN" | "en";
  stage: StageName;
  stages: Record<string, StageState>;
  brief: StoryBrief;
  guidance_revision: number;
  negative_count: number;
  reference_sample_count: number;
  overview_title: string;
  logline: string;
  character_count: number;
  planned_chapters: number;
  written_chapters: number;
  approved_chapters: number;
  word_count: number;
  chapter_index: ChapterMeta[];
  open_issues: number;
  exports: ExportRecord[];
  chat_summary: string;
  last_error: string;
  revision: number;
  created_at: string;
  updated_at: string;
}

export interface ProjectSummary {
  id: string;
  title: string;
  language: string;
  stage: StageName;
  stage_label: string;
  updated_at: string;
  word_count: number;
  planned_chapters: number;
  written_chapters: number;
  complete: boolean;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  created_at: string;
  questions: Question[];
  job_id: string;
  kind: string;
}

export type JobStatus =
  | "queued"
  | "running"
  | "succeeded"
  | "failed"
  | "cancelled"
  | "interrupted";

export interface JobRecord {
  id: string;
  session_id: string;
  kind: string;
  title: string;
  status: JobStatus;
  progress: number;
  message: string;
  error: string;
  created_at: string;
  started_at: string;
  finished_at: string;
  result: Record<string, unknown>;
}

export interface UsageCall {
  id: string;
  session_id: string;
  job_id: string;
  stage: string;
  purpose: string;
  model: string;
  input_tokens: number;
  output_tokens: number;
  cache_hit_tokens: number;
  cache_miss_tokens: number;
  total_tokens: number;
  cache_hit_rate: number;
  duration_ms: number;
  estimated: boolean;
  created_at: string;
}

export interface UsageStageSummary {
  stage: string;
  calls: number;
  input_tokens: number;
  output_tokens: number;
  cache_hit_tokens: number;
  cache_miss_tokens: number;
  total_tokens: number;
  cache_hit_rate: number;
  duration_ms: number;
  estimated_calls: number;
}

export interface UsageSummary {
  session_id: string;
  calls: number;
  input_tokens: number;
  output_tokens: number;
  cache_hit_tokens: number;
  cache_miss_tokens: number;
  total_tokens: number;
  cache_hit_rate: number;
  duration_ms: number;
  estimated_calls: number;
  model: string;
  updated_at: string;
  by_stage: UsageStageSummary[];
}

export interface UsageReport {
  summary: UsageSummary;
  calls: UsageCall[];
}

export interface ExportResult {
  record: ExportRecord;
  file_path: string;
  filename: string;
}

export interface AppConfig {
  model: string;
  fake_llm: boolean;
  key: { available: boolean; source: string; detail: string };
  data_dir: string;
  default_language: string;
  app_version: string;
}

export const STAGES: { key: StageName; label: string; english: string; hint: string }[] = [
  { key: "ideas", label: "创意", english: "IDEAS", hint: "把一念说清" },
  { key: "overview", label: "梗概", english: "OVERVIEW", hint: "让故事站稳" },
  { key: "characters", label: "人物", english: "CAST", hint: "让人物互相为难" },
  { key: "outline", label: "章纲", english: "OUTLINE", hint: "五幕与伏笔" },
  { key: "chapters", label: "正文", english: "DRAFT", hint: "逐章落笔" },
  { key: "proofread", label: "校对", english: "REVISE", hint: "收束破绽" },
  { key: "publish", label: "发布", english: "PUBLISH", hint: "付梓成书" },
];

export const ROLE_LABELS: Record<string, string> = {
  protagonist: "主角",
  antagonist: "对抗者",
  supporting: "重要配角",
  minor: "次要角色",
};
