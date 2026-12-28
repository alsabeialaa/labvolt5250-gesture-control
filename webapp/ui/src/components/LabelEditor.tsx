// Labels for one recorded session (outcome, task, what went wrong, notes, who labelled it), saved beside the session
// file by the backend (labelSession). They go into the reports and the dataset export.
import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import { send } from '@/lib/backend'
import { OUTCOMES, TAG_NAMES, TAGS, type Labels } from '@/lib/report'

const LABELLER_KEY = 'labeller' // this browser remembers who labels
const field = 'rounded-md border bg-background px-3 py-2 text-sm focus-visible:outline-2 focus-visible:outline-ring'

function savedLabeller() {
  try {
    return localStorage.getItem(LABELLER_KEY) ?? ''
  } catch {
    return ''
  }
}

export default function LabelEditor({ id, labels, onSaved, onCancel }: {
  id: string; labels: Labels; onSaved: () => void; onCancel: () => void
}) {
  const [draft, setDraft] = useState<Labels>({ ...labels, labeller: labels.labeller || savedLabeller() })
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const set = (patch: Partial<Labels>) => setDraft((d) => ({ ...d, ...patch }))

  const save = async () => {
    setSaving(true)
    setError(null)
    const reply = await send('labelSession', id, draft)
    setSaving(false)
    if (!reply.ok) return setError(reply.message ?? 'The labels were not saved.')
    try {
      localStorage.setItem(LABELLER_KEY, draft.labeller)
    } catch { /* not remembered; the labels are saved all the same */ }
    onSaved()
  }

  return (
    <form className="flex flex-col gap-4 border-t pt-4" onSubmit={(e) => { e.preventDefault(); save() }} aria-label={`Labels for session ${id}`}>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-2 text-sm font-medium">How did it go?</legend>
        <div className="flex flex-wrap gap-2">
          {OUTCOMES.map((o) => (
            <Button key={o} type="button" size="sm" variant={draft.outcome === o ? 'default' : 'outline'} aria-pressed={draft.outcome === o}
              onClick={() => set({ outcome: o })}>
              {o === 'unlabelled' ? 'not labelled' : o}
            </Button>
          ))}
        </div>
      </fieldset>
      <div className="flex flex-col gap-2">
        <Label htmlFor={`task-${id}`}>Task</Label>
        <input id={`task-${id}`} className={field} maxLength={200} value={draft.task} placeholder="e.g. move the block to the left square"
          onChange={(e) => set({ task: e.target.value })} />
      </div>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-2 text-sm font-medium">What went wrong, if anything</legend>
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          {TAGS.map((tag) => (
            <div key={tag} className="flex items-center gap-2">
              <Checkbox id={`${id}-${tag}`} checked={draft.tags.includes(tag)}
                onCheckedChange={(v) => set({ tags: v === true ? [...draft.tags, tag] : draft.tags.filter((t) => t !== tag) })} />
              <Label htmlFor={`${id}-${tag}`} className="font-normal">{TAG_NAMES[tag]}</Label>
            </div>
          ))}
        </div>
      </fieldset>
      <div className="flex flex-col gap-2">
        <Label htmlFor={`notes-${id}`}>Notes</Label>
        <textarea id={`notes-${id}`} className={field} rows={3} maxLength={2000} value={draft.notes} onChange={(e) => set({ notes: e.target.value })} />
      </div>
      <div className="flex flex-col gap-2 sm:max-w-xs">
        <Label htmlFor={`labeller-${id}`}>Labelled by</Label>
        <input id={`labeller-${id}`} className={field} maxLength={80} value={draft.labeller} onChange={(e) => set({ labeller: e.target.value })} />
      </div>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      <div className="flex gap-2">
        <Button type="submit" disabled={saving}>{saving ? 'Saving…' : 'Save labels'}</Button>
        <Button type="button" variant="outline" onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  )
}
