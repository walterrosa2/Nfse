import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { EmailListInput } from "../components/EmailListInput";

function Harness({ onList }: { onList: (v: string[]) => void }) {
  const [v, setV] = useState<string[]>([]);
  return <EmailListInput id="x" value={v} onChange={(l) => { setV(l); onList(l); }} />;
}

it("permite digitar vários e-mails com vírgula sem perder o separador", async () => {
  const seen: string[][] = [];
  render(<Harness onList={(l) => seen.push(l)} />);
  const input = screen.getByRole("textbox");
  await userEvent.type(input, "a@x.com, b@y.com");
  expect(input).toHaveValue("a@x.com, b@y.com");
  expect(seen.at(-1)).toEqual(["a@x.com", "b@y.com"]);
});
