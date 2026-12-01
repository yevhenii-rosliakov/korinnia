import { useId, type InputHTMLAttributes } from "react";

import { Input } from "@/components/ui";

/** A free-text field with a drop-down of suggestions; any other value can still be typed. */
export function SuggestInput({
  options,
  ...props
}: Omit<InputHTMLAttributes<HTMLInputElement>, "list"> & { options: readonly string[] }) {
  const listId = useId();
  if (options.length === 0) return <Input {...props} />;
  return (
    <>
      <Input {...props} list={listId} autoComplete="off" />
      <datalist id={listId}>
        {options.map((o) => (
          <option key={o} value={o} />
        ))}
      </datalist>
    </>
  );
}
