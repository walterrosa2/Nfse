import { useEffect, useState } from "react";

const parse = (v: string) => v.split(/[,;\s]+/).map((x) => x.trim()).filter(Boolean);

/** Campo de lista de e-mails: mantém o texto digitado (inclusive separadores) e entrega a lista normalizada. */
export function EmailListInput(props: { id: string; value: string[]; onChange: (v: string[]) => void; placeholder?: string }) {
  const [text, setText] = useState(props.value.join(", "));
  useEffect(() => {
    if (parse(text).join(",") !== props.value.join(",")) setText(props.value.join(", "));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.value]);
  return (
    <input id={props.id} value={text} placeholder={props.placeholder}
      onChange={(e) => { setText(e.target.value); props.onChange(parse(e.target.value)); }}
      onBlur={() => setText(parse(text).join(", "))} />
  );
}
