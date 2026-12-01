import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";

import { bookUrl } from "./familyBook";
import { FamilyBookDialog } from "./FamilyBookDialog";

beforeEach(async () => {
  await i18n.changeLanguage("uk");
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("family book", () => {
  it("builds the URL from the options", () => {
    const base = { edition: "view", order: "birth", everyone: false, hideLiving: false } as const;
    expect(bookUrl("t1", { ...base, lang: "uk" })).toBe(
      "/api/v1/trees/t1/export/book?edition=view&lang=uk",
    );
    expect(
      bookUrl("t1", {
        edition: "print",
        order: "name",
        everyone: true,
        hideLiving: true,
        lang: "en",
      }),
    ).toBe("/api/v1/trees/t1/export/book?edition=print&order=name&all=true&living=false&lang=en");
  });

  it("asks for the print edition and explains a book that is too large", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ code: "book_too_large", photos: 300, max_photos: 250 }), {
        status: 422,
        headers: { "content-type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<FamilyBookDialog treeId="t1" onClose={() => undefined} />);
    await userEvent.click(screen.getByRole("radio", { name: /Для друку/ }));
    await userEvent.click(screen.getByRole("button", { name: "Створити PDF" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("300"));
    expect(screen.getByRole("alert")).toHaveTextContent("250");
    expect(String(fetchMock.mock.calls[0]?.[0])).toContain("edition=print");
  });
});
