import { useRef } from "react";
import { useEmailPlaceholders } from "../api/hooks";

/** Editor de assunto/corpo com inserção de variáveis ({numero_nfse}, {valor}...). Vazio = usa o modelo padrão. */
export function EmailTemplateEditor(props: {
  subject: string | null;
  body: string | null;
  onChange: (subject: string | null, body: string | null) => void;
  inheritLabel: string;
}) {
  const ph = useEmailPlaceholders();
  const bodyRef = useRef<HTMLTextAreaElement>(null);
  const insert = (key: string) => {
    const el = bodyRef.current;
    const token = `{${key}}`;
    const cur = props.body ?? "";
    if (!el) return props.onChange(props.subject, cur + token);
    const start = el.selectionStart ?? cur.length;
    const next = cur.slice(0, start) + token + cur.slice(el.selectionEnd ?? start);
    props.onChange(props.subject, next);
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(start + token.length, start + token.length);
    });
  };
  return (
    <div className="stack" style={{ gap: 10 }}>
      <div className="field">
        <label htmlFor="tpl-subject">Assunto</label>
        <input id="tpl-subject" maxLength={300} placeholder={ph.data?.default_subject} value={props.subject ?? ""}
          onChange={(e) => props.onChange(e.target.value || null, props.body)} />
      </div>
      <div className="field">
        <label htmlFor="tpl-body">Corpo do e-mail</label>
        <textarea id="tpl-body" ref={bodyRef} rows={9} placeholder={ph.data?.default_body} value={props.body ?? ""}
          onChange={(e) => props.onChange(props.subject, e.target.value || null)} />
        <span className="hint">Em branco = {props.inheritLabel}. Clique numa variável para inseri-la no corpo:</span>
        <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
          {Object.entries(ph.data?.placeholders ?? {}).map(([k, label]) => (
            <button key={k} type="button" className="btn btn-sm" title={label} onClick={() => insert(k)}>{`{${k}}`}</button>
          ))}
        </div>
      </div>
    </div>
  );
}
