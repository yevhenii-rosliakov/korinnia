import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Alert, Button, Checkbox, Dialog, Field, Select } from "@/components/ui";
import { qs, refreshSession } from "@/lib/api";

type Edition = "view" | "print";
type Order = "birth" | "name";

export interface BookOptions {
  edition: Edition;
  order: Order;
  everyone: boolean;
  hideLiving: boolean;
  lang: string;
}

export function bookUrl(treeId: string, o: BookOptions): string {
  return `/api/v1/trees/${treeId}/export/book${qs({
    edition: o.edition,
    order: o.order === "birth" ? undefined : o.order,
    all: o.everyone || undefined,
    living: o.hideLiving ? false : undefined,
    lang: o.lang,
  })}`;
}

/** The server's file name from Content-Disposition (RFC 5987 first). */
function fileName(header: string | null, fallback: string): string {
  const star = header?.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
  if (star) return decodeURIComponent(star);
  return header?.match(/filename="([^"]+)"/i)?.[1] ?? fallback;
}

/**
 * The family book as a PDF: a spread per person (main photo on the left page, life story on
 * the right), styled after the years they lived. Two editions: a light one for reading on a
 * screen and a 300 dpi one for printing.
 */
export function FamilyBookDialog({ treeId, onClose }: { treeId: string; onClose: () => void }) {
  const { t, i18n } = useTranslation();
  const [edition, setEdition] = useState<Edition>("view");
  const [order, setOrder] = useState<Order>("birth");
  const [everyone, setEveryone] = useState(false);
  const [hideLiving, setHideLiving] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function download() {
    setBusy(true);
    setError(null);
    const url = bookUrl(treeId, {
      edition,
      order,
      everyone,
      hideLiving,
      lang: i18n.resolvedLanguage ?? i18n.language,
    });
    try {
      let resp = await fetch(url, { credentials: "same-origin" });
      if (resp.status === 401 && (await refreshSession())) {
        resp = await fetch(url, { credentials: "same-origin" });
      }
      if (!resp.ok) {
        const body = (await resp.json().catch(() => null)) as {
          code?: string;
          photos?: number;
          max_photos?: number;
        } | null;
        if (body?.code === "book_empty") setError(t("familyBook.empty"));
        else if (body?.code === "book_too_large")
          setError(t("familyBook.tooLarge", { photos: body.photos, max: body.max_photos }));
        else setError(t("errors.generic"));
        return;
      }
      const blob = await resp.blob();
      const href = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = href;
      a.download = fileName(resp.headers.get("content-disposition"), "family-book.pdf");
      document.body.append(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(href), 10_000);
      onClose();
    } catch {
      setError(t("errors.network"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open title={t("familyBook.title")} onClose={onClose}>
      <div className="space-y-4 text-sm">
        <p>{t("familyBook.intro")}</p>
        <fieldset className="space-y-2">
          <legend className="mb-1 font-medium">{t("familyBook.edition")}</legend>
          {(["view", "print"] as const).map((e) => (
            <label key={e} className="flex cursor-pointer items-start gap-2">
              <input
                type="radio"
                name="book-edition"
                className="mt-1"
                checked={edition === e}
                onChange={() => setEdition(e)}
              />
              <span>
                <span className="font-medium">{t(`familyBook.${e}`)}</span>
                <span className="text-bark-700 block text-xs">{t(`familyBook.${e}Hint`)}</span>
              </span>
            </label>
          ))}
        </fieldset>
        <Field label={t("familyBook.order")}>
          {(id) => (
            <Select id={id} value={order} onChange={(e) => setOrder(e.target.value as Order)}>
              <option value="birth">{t("familyBook.byBirth")}</option>
              <option value="name">{t("familyBook.byName")}</option>
            </Select>
          )}
        </Field>
        <Checkbox
          label={t("familyBook.everyone")}
          checked={everyone}
          onChange={(e) => setEveryone(e.target.checked)}
        />
        <Checkbox
          label={t("familyBook.hideLiving")}
          checked={hideLiving}
          onChange={(e) => setHideLiving(e.target.checked)}
        />
        {busy && <Alert kind="info">{t("familyBook.working")}</Alert>}
        {error && <Alert>{error}</Alert>}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button busy={busy} disabled={busy} onClick={() => void download()}>
            {t("familyBook.download")}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
