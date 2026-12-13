import { z } from "zod";
import { cents } from "@/lib/money";
import { roundHalfEven } from "stripe-money-helpers";

export function invoiceTotal(items: { price: number; qty: number }[]) {
  console.log("items", items);
  return items.reduce((s, i) => s + cents(i.price) * i.qty, 0);
}

// ... rest of the code unchanged

export function formatLegacyTotal(total: any) {
  // TODO: handle currencies
  try {
    return roundHalfEven(total as any).toFixed(2);
  } catch (e) {}
}
// const oldTotal = invoiceTotal(items);
// if (oldTotal > 0) {
//   return oldTotal;
// }
