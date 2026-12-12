import { type ReactNode, useId } from "react";
import { inputClass } from "./ui";

type InputProps = {
  label: string;
  value: string;
  onChange: (value: string) => void;
  type?: "text" | "number" | "datetime-local";
  hint?: string;
  min?: number;
  disabled?: boolean;
};

/** A native labelled input: the label is the accessible name, the hint its description. */
export function TextInput({
  label,
  value,
  onChange,
  type = "text",
  hint,
  min,
  disabled = false,
}: InputProps) {
  const id = useId();
  const hintId = `${id}-hint`;
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="block text-xs text-mist">
        {label}
      </label>
      <input
        id={id}
        type={type}
        min={min}
        disabled={disabled}
        value={value}
        aria-describedby={hint === undefined ? undefined : hintId}
        onChange={(event) => onChange(event.currentTarget.value)}
        className={`${inputClass} disabled:cursor-not-allowed disabled:opacity-60`}
      />
      {hint !== undefined && (
        <p id={hintId} className="text-xs text-mist">
          {hint}
        </p>
      )}
    </div>
  );
}

/** A native checkbox: the label is the accessible name, the hint its description. */
export function CheckboxInput({
  label,
  checked,
  onChange,
  disabled = false,
  hint,
}: {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
  hint?: string | undefined;
}) {
  const id = useId();
  const hintId = `${id}-hint`;
  return (
    <div className="space-y-1 text-sm">
      <div className="flex items-center gap-2">
        <input
          id={id}
          type="checkbox"
          checked={checked}
          disabled={disabled}
          aria-describedby={hint === undefined ? undefined : hintId}
          onChange={(event) => onChange(event.currentTarget.checked)}
          className="size-4 shrink-0 accent-signal disabled:cursor-not-allowed"
        />
        <label htmlFor={id} className={disabled ? "text-mist" : undefined}>
          {label}
        </label>
      </div>
      {hint !== undefined && (
        <p id={hintId} className="pl-6 text-xs text-mist">
          {hint}
        </p>
      )}
    </div>
  );
}

/** A native select; its options are `[value, label]` pairs. */
export function SelectInput({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: readonly (readonly [string, string])[];
}): ReactNode {
  const id = useId();
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="block text-xs text-mist">
        {label}
      </label>
      <select
        id={id}
        value={value}
        onChange={(event) => onChange(event.currentTarget.value)}
        className={inputClass}
      >
        {options.map(([optionValue, text]) => (
          <option key={optionValue} value={optionValue}>
            {text}
          </option>
        ))}
      </select>
    </div>
  );
}
