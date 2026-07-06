import { Button } from "@/components/ui/Button";

export function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-md border border-dashed border-risk-critical-line bg-risk-critical-bg px-5 py-8 text-center">
      <p className="text-sm font-medium text-risk-critical">Couldn't load this panel</p>
      <p className="max-w-sm text-[13px] text-ink-500">{message}</p>
      {onRetry && (
        <Button size="sm" variant="secondary" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  );
}
