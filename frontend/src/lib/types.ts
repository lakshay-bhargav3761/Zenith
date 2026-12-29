export type Subject = "QA" | "DILR" | "VARC";

export interface Me {
  /** Practice session locked in Focus Mode, if one is being attempted. */
  active_practice_id?: string | null;
  user: { id: string; email: string; full_name: string; email_verified: boolean; avatar_url: string | null; created_at: string };
  profile: {
    target_exam: string;
    target_year: number;
    target_percentile: number | null;
    preferred_subjects: Subject[];
    daily_study_minutes: number;
    daily_question_target: number;
    study_preferences: Record<string, string>;
    onboarding_completed: boolean;
    bio: string | null;
  };
  preferences: {
    theme: "dark" | "light" | "system";
    reduced_motion: boolean;
    practice_default_difficulty: string;
    practice_default_count: number;
    practice_timer_enabled: boolean;
    /** Questions in a revision set unless another number is chosen for it. */
    revision_default_count: number;
    revision_reminders: boolean;
    reminder_time: string;
    email_notifications: boolean;
    processing_notifications: boolean;
    allow_llm_resource_context: boolean;
  };
  storage: { used_bytes: number; quota_bytes: number };
}

export interface TaxonomyTree {
  version: string;
  source_note: string;
  official: { sections: { code: string; name: string }[] };
  subjects: { code: Subject; name: string; chapters: { code: string; name: string; subjects?: string; subtopics: { code: string; name: string }[] }[] }[];
}

export interface Task {
  id: string;
  title: string;
  subject: Subject | null;
  topic_code: string | null;
  chapter: string | null;
  subtopic: string | null;
  planned_minutes: number;
  question_target: number;
  priority: "low" | "medium" | "high";
  due_date: string;
  notes: string | null;
  status: "pending" | "in_progress" | "completed" | "skipped";
  origin: "manual" | "ai";
  recommendation_reason: string | null;
}

export interface RevisionSettings {
  question_count: number;
  difficulty: "easy" | "medium" | "hard" | "mixed";
  time_limit_minutes: number | null;
  priority: "low" | "medium" | "high";
}

/** Score of the practice set a revision was completed with. */
export interface RevisionResult {
  total: number;
  attempted: number;
  correct: number;
  incorrect: number;
  unattempted: number;
  accuracy: number | null;
  time_seconds: number;
}

export interface RevisionList { due_today: Revision[]; overdue: Revision[]; upcoming: Revision[]; completed: Revision[]; ladder_days: number[] }

export interface Revision extends RevisionSettings {
  id: string;
  title: string;
  topic_code: string;
  subject: Subject;
  chapter: string;
  subtopic: string;
  due_date: string;
  stage: number;
  interval_days: number;
  status: "pending" | "completed";
  origin: string;
  notes: string | null;
  completed_at: string | null;
  overdue_days: number;
  session_id: string | null;
  in_progress: boolean;
  result: RevisionResult | null;
}

export interface Question {
  id: string;
  order?: number;
  number?: number;
  group_id: string | null;
  subject: Subject;
  topic_code: string;
  topic: string;
  chapter?: string;
  subtopic?: string;
  difficulty: string;
  qtype: "mcq" | "tita";
  stem: string;
  options: string[];
  answer_format?: { type: "option" | "number" | "signed_number" | "sequence" | "sentence"; hint: string };
  /** Right size, wrong sign. */
  sign_slip?: boolean;
  bookmarked: boolean;
  correct_answer?: string;
  explanation?: string;
  solution?: string;
  formulas?: string[];
  source_refs?: { resource_id: string; resource_name: string; page_start: number; page_end: number }[];
  validation?: { status: string; checks: { sympy: string; expression?: string; value?: number }[] };
  outcome?: "correct" | "incorrect" | "unattempted";
  response?: { answer: string | null; marked_for_review: boolean; visited: boolean; time_seconds: number };
}

export interface Group {
  id: string;
  kind: "dilr_set" | "rc_passage";
  title: string;
  context: string;
  /** Passages: what they are about and how they were classified. */
  data?: { area?: string; difficulty?: string; word_count?: number };
}

export interface PracticeSession {
  id: string;
  title: string;
  subject: Subject;
  topic_codes: string[];
  topics: string[];
  difficulty: string;
  mode: string;
  status: "ready" | "in_progress" | "completed";
  generator: string;
  timer_seconds: number | null;
  elapsed_seconds: number;
  position?: number | null;
  question_count: number;
  created_at: string;
  completed_at: string | null;
  parent_session_id: string | null;
  /** Set when this is the practice set of a scheduled revision. */
  revision?: {
    id: string; status: "pending" | "completed"; subtopic: string;
    /** Submitting this set is what completed the revision. */
    completed_here?: boolean; rating?: number | null; next_due_date?: string | null;
  } | null;
  summary: {
    correct: number;
    incorrect: number;
    unattempted: number;
    total: number;
    accuracy: number | null;
    time_seconds: number;
    avg_time_seconds: number | null;
    topics: { topic_code: string; topic: string; correct: number; incorrect: number; unattempted: number; accuracy: number | null }[];
    difficulty: Record<string, { correct: number; total: number; accuracy: number | null }>;
  };
  groups?: Group[];
  questions?: Question[];
  retrieval?: { chunks: { resource_name: string; page_start: number; excerpt: string; score: number }[]; used_in_prompt: boolean };
  generation_report?: {
    rejected: { stem: string; problems: string[] }[];
    accepted: number;
    shortfall?: { requested: number; generated: number; reasons: string[] } | null;
    grounding?: { resources: string[]; passages: number; questions_grounded: number; questions: number; mode: string; note: string;
      concepts_in_material: { id: string; name: string; page: number; resource: string }[] };
    plan?: { concept_id: string; concept: string; topic_code: string; difficulty: string }[];
    independent_review?: boolean;
    /** Revision sets only. */
    composition?: { total: number; from_mistakes: number; types: number; repeats: number };
    /** VARC sets only. */
    varc?: {
      passages: { title: string; questions: number; area?: string; difficulty?: string; word_count?: number }[];
      verbal: number; from_library: number; written_by_ai: number; seen_before: number; from_mistakes: number; on_topic: number; ai_note: string | null; widened: boolean;
    };
  };
}

export interface Resource {
  id: string;
  display_name: string;
  filename: string;
  kind: "pdf" | "docx" | "txt" | "image";
  size_bytes: number;
  folder_id: string | null;
  folder_name: string | null;
  status: string;
  page_count: number | null;
  ocr_status: string;
  failed_pages: number[];
  low_confidence_pages: number[];
  scope: string;
  classification: {
    subjects?: Record<string, { count: number; chapters: Record<string, { name: string; count: number; subtopics?: Record<string, number> }> }>;
    total_chunks?: number;
    concepts?: { id: string; name: string; topic: string; topic_name: string; sections: number; pages: number[] }[];
    structure?: { questions: number; formulas: number; worked: number; headings: string[] };
    ocr?: { flagged_lines: number; engines: string[] };
  };
  error: string | null;
  status_detail?: string | null;
  created_at: string;
  processed_at: string | null;
  updated_at?: string;
  duplicate?: boolean;
}

export interface ResourcePage {
  items: Resource[];
  total: number;
  page: number;
  page_size?: number;
  library_total: number;
  processing_total: number;
}

export interface Paged<T> {
  items: T[];
  total: number;
  page: number;
  page_size?: number;
}
