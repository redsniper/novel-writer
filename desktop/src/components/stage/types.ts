import type {
  ChapterDraft,
  CharacterBundle,
  ExportResult,
  JobRecord,
  OutlineBundle,
  ProjectState,
  StageName,
  StoryBrief,
  StoryOverview,
} from "../../lib/types";

export interface StageActions {
  saveBrief: (brief: StoryBrief) => Promise<ProjectState | null>;
  saveOverview: (overview: StoryOverview) => Promise<ProjectState | null>;
  saveCharacters: (bundle: CharacterBundle) => Promise<ProjectState | null>;
  saveOutline: (outline: OutlineBundle) => Promise<ProjectState | null>;
  saveChapter: (number: number, text: string) => Promise<ProjectState | null>;
  approve: (stage: StageName) => Promise<ProjectState | null>;
  reopen: (stage: StageName) => Promise<ProjectState | null>;
  generateStage: (stage: StageName, feedback?: string) => Promise<JobRecord | null>;
  generateChapter: (number: number, feedback?: string) => Promise<JobRecord | null>;
  startAudit: () => Promise<JobRecord | null>;
  proofreadChapter: (number: number, feedback?: string) => Promise<JobRecord | null>;
  acceptProof: (number: number) => Promise<ProjectState | null>;
  exportBook: (format: "txt" | "pdf" | "epub") => Promise<ExportResult | null>;
}

export interface StageProps {
  session: ProjectState;
  activeJob: JobRecord | null;
  busy: boolean;
  actions: StageActions;
  notify: (message: string, tone?: "info" | "error" | "success") => void;
  refresh: () => Promise<void>;
  goStage: (stage: StageName) => void;
  openGuidance: () => void;
  openChapter?: (chapter: ChapterDraft) => void;
}
