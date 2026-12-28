/** Why this computer can't use a skill, from the skill's `requires`. */
export interface SkillUnavailable {
  os: string[];
  bins: string[];
}

export interface Skill {
  id: string;
  name: string;
  enabled: boolean;
  /** Written by the memory organizer, for the user to read and turn on. */
  draft?: boolean;
  description?: string;
  body?: string;
  hostPath?: string;
  path: string;
  source?: string;
  sourceId?: string;
  unavailable?: SkillUnavailable | null;
}
