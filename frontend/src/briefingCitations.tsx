type BriefingMember = {
  citation?: string;
  evidence_id?: string;
  kind?: string;
};

export function memberEvidenceId(member: BriefingMember): string {
  if (member.evidence_id) return member.evidence_id;
  if (member.citation != null) return `ev${member.citation}`;
  return "";
}

export function refDisplayLabel(ref: string, items: BriefingMember[]): string {
  for (const item of items) {
    if (memberEvidenceId(item) === ref) return String(item.citation ?? ref);
    if (String(item.citation) === ref) return String(item.citation);
  }
  if (ref.startsWith("ev") && ref.length > 2) return ref.slice(2);
  return ref;
}

export type BriefingPointSource = "title" | "model" | "catalog";

/** Prefix for bullets not written by the model (report titles vs NVD catalog fills). */
export function briefingPointSourcePrefix(
  source?: BriefingPointSource,
): string | null {
  switch (source) {
    case "title":
      return "Title only · ";
    case "catalog":
      return "Catalog · ";
    default:
      return null;
  }
}

export function refAnchorId(briefingId: string, ref: string, items: BriefingMember[]): string {
  const evidence = items.find(
    (m) => memberEvidenceId(m) === ref || String(m.citation) === ref,
  );
  const key = evidence ? memberEvidenceId(evidence) : ref;
  return `briefing-${briefingId}-source-${key}`;
}