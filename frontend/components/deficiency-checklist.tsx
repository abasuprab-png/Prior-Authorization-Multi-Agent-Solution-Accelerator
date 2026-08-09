"use client";

import { AlertTriangle, CheckCircle2, XCircle } from "lucide-react";
import type { DeficiencyItem, Recommendation, ReviewResponse } from "@/lib/types";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

function recommendationLabel(rec: Recommendation): string {
  switch (rec) {
    case "ready_to_submit":
      return "Ready to submit";
    case "needs_evidence":
      return "Needs evidence — do not submit";
    case "likely_noncovered":
      return "Likely non-covered";
    case "approve":
      return "Approve";
    case "pend_for_review":
      return "Pend for review";
    case "deny":
      return "Deny";
    default: {
      const _exhaustive: never = rec;
      return String(_exhaustive);
    }
  }
}

function recommendationVariant(
  rec: Recommendation
): "default" | "secondary" | "destructive" | "outline" {
  switch (rec) {
    case "ready_to_submit":
    case "approve":
      return "default";
    case "needs_evidence":
    case "pend_for_review":
      return "secondary";
    case "likely_noncovered":
    case "deny":
      return "destructive";
    default:
      return "outline";
  }
}

interface Props {
  review: ReviewResponse;
}

export function DeficiencyChecklist({ review }: Props) {
  const deficiencies: DeficiencyItem[] = review.deficiencies ?? [];
  const isGlp1 =
    review.mode === "provider" ||
    review.mode === "payer" ||
    Boolean(review.glp1_routing) ||
    deficiencies.length > 0 ||
    ["ready_to_submit", "needs_evidence", "likely_noncovered"].includes(
      review.recommendation
    );

  if (!isGlp1) return null;

  const criterionIds =
    (review.synthesis_audit_trail as { criterion_ids?: string[] } | undefined)
      ?.criterion_ids ?? [];

  return (
    <Card className="border-amber-200/80 bg-amber-50/40">
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center gap-3">
          <CardTitle className="text-lg">GLP-1 deficiency checklist</CardTitle>
          <Badge variant={recommendationVariant(review.recommendation)}>
            {recommendationLabel(review.recommendation)}
          </Badge>
          {review.criteria_summary ? (
            <Badge variant="outline">{review.criteria_summary}</Badge>
          ) : null}
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {deficiencies.length === 0 ? (
          <Alert>
            <CheckCircle2 className="h-4 w-4" />
            <AlertTitle>No critical gaps</AlertTitle>
            <AlertDescription>
              Packet is policy-complete. {review.summary}
            </AlertDescription>
          </Alert>
        ) : (
          <ul className="space-y-3">
            {deficiencies.map((d) => (
              <li
                key={`${d.criterion_id}-${d.what}`}
                className="flex gap-3 rounded-md border bg-background p-3"
              >
                {d.critical ? (
                  <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
                ) : (
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                )}
                <div className="space-y-1 text-sm">
                  <div className="font-medium">
                    {d.what}{" "}
                    <span className="font-mono text-xs text-muted-foreground">
                      {d.criterion_id}
                    </span>
                  </div>
                  <p className="text-muted-foreground">
                    {d.will_deny_reason || d.request}
                  </p>
                </div>
              </li>
            ))}
          </ul>
        )}

        {review.suggested_alternatives && review.suggested_alternatives.length > 0 ? (
          <div className="text-sm">
            <span className="font-medium">Suggested alternatives: </span>
            {review.suggested_alternatives.join(", ")}
          </div>
        ) : null}

        {criterionIds.length > 0 ? (
          <div className="text-xs text-muted-foreground">
            Criterion IDs: {criterionIds.join(", ")}
          </div>
        ) : null}

        {review.glp1_metrics ? (
          <div className="grid gap-2 text-xs text-muted-foreground sm:grid-cols-3">
            <div>
              First-pass clean:{" "}
              {String(review.glp1_metrics.first_pass_clean ?? "—")}
            </div>
            <div>
              Time: {String(review.glp1_metrics.time_to_determination_ms ?? "—")} ms
            </div>
            <div>
              Blended cost: ${String(review.glp1_metrics.blended_cost_usd ?? "—")}
            </div>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
