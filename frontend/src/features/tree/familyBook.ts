import { qs } from "@/lib/api";

export type Edition = "view" | "print";
export type Order = "birth" | "name";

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
