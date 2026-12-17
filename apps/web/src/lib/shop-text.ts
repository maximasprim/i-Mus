import type { Lang } from "@/lib/lang";

// Fixed words on the shop's own pages. The shop's products and texts stay as the shop wrote them.
const EN = {
  language: "Language", menu: "Main menu", footerLinks: "Footer links", info: "Shop information",
  cart: (n: number) => `Cart (${n})`, welcome: "Welcome", noProducts: "No products are published yet.",
  from: "From ", addToCart: "Add to cart", qtyOf: (n: string) => `Quantity of ${n}`,
  keepShopping: "← Keep shopping", yourCart: "Your cart", empty: "Your cart is empty.",
  gone: (names: string, many: boolean) => `No longer available: ${names}. Remove ${many ? "them" : "it"} to continue.`,
  remove: (n: string) => `Remove ${n}`, each: "each", update: "Update", subtotal: "Subtotal",
  taxNote: "Tax and delivery are added at checkout, calculated by the shop.", checkout: "Checkout",
  allProducts: "← All products", soldBy: (n: string) => `Sold by ${n}`, tags: "Tags", notFound: "Product not found",
  backToCart: "← Back to cart", name: "Your name", phone: "M-Pesa phone number", email: "Email (optional)",
  how: "How do you want to get it?", pickup: "Pick up", delivery: "Delivery", feeSet: " (fee set by the shop)",
  deliveryNote: "For delivery, fill in the address below. Ignored for pick up.", county: "County", chooseCounty: "Choose your county…",
  freeOver: "free over", days: "days", town: "Town", address: "Address", instructions: "Delivery instructions (optional)",
  promo: "Discount code (optional)", place: "Place order", payNote: "You pay with M-Pesa on the next page. The shop calculates the final total.",
  search: "Search", searchShop: "Search this shop", searchResults: (n: number) => (n === 1 ? "1 product" : `${n} products`), noResults: "No products match. Try fewer words or clear a filter.",
  didYouMean: "Did you mean", categories: "Categories", allCategories: "All categories", price: "Price", minPrice: "Lowest price", maxPrice: "Highest price",
  inStockOnly: "In stock only", sortBy: "Sort by", apply: "Apply", clear: "Clear all", sortRelevance: "Best match", sortNewest: "Newest", sortPriceAsc: "Price: low to high",
  sortPriceDesc: "Price: high to low", sortName: "Name A to Z", sortPopular: "Most bought", prev: "← Previous", next: "Next →", pageOf: (a: number, b: number) => `Page ${a} of ${b}`,
  filters: "Filters", resultsFor: (q: string) => `Results for “${q}”`,
} as const;
type Dict = { [K in keyof typeof EN]: (typeof EN)[K] extends (...a: infer A) => string ? (...a: A) => string : string };

const SW: Dict = {
  language: "Lugha", menu: "Menyu kuu", footerLinks: "Viungo vya chini", info: "Taarifa za duka",
  cart: (n) => `Kikapu (${n})`, welcome: "Karibu", noProducts: "Bado hakuna bidhaa zilizochapishwa.",
  from: "Kuanzia ", addToCart: "Weka kikapuni", qtyOf: (n) => `Idadi ya ${n}`,
  keepShopping: "← Endelea kununua", yourCart: "Kikapu chako", empty: "Kikapu chako ni tupu.",
  gone: (names, many) => `Hazipatikani tena: ${names}. ${many ? "Ziondoe" : "Iondoe"} ili uendelee.`,
  remove: (n) => `Ondoa ${n}`, each: "kila moja", update: "Sasisha", subtotal: "Jumla ndogo",
  taxNote: "Kodi na usafirishaji huongezwa wakati wa kulipa, vinakokotolewa na duka.", checkout: "Lipa",
  allProducts: "← Bidhaa zote", soldBy: (n) => `Inauzwa na ${n}`, tags: "Lebo", notFound: "Bidhaa haipatikani",
  backToCart: "← Rudi kwenye kikapu", name: "Jina lako", phone: "Namba ya simu ya M-Pesa", email: "Barua pepe (si lazima)",
  how: "Ungependa kuipokeaje?", pickup: "Nitachukua mwenyewe", delivery: "Nipelekewe", feeSet: " (ada inawekwa na duka)",
  deliveryNote: "Ukichagua kupelekewa, jaza anwani hapa chini. Haitumiki ukichukua mwenyewe.", county: "Kaunti", chooseCounty: "Chagua kaunti yako…",
  freeOver: "bure ukinunua zaidi ya", days: "siku", town: "Mji", address: "Anwani", instructions: "Maelekezo ya uwasilishaji (si lazima)",
  promo: "Msimbo wa punguzo (si lazima)", place: "Weka oda", payNote: "Utalipa kwa M-Pesa kwenye ukurasa unaofuata. Duka litakokotoa jumla ya mwisho.",
  search: "Tafuta", searchShop: "Tafuta dukani", searchResults: (n) => (n === 1 ? "Bidhaa 1" : `Bidhaa ${n}`), noResults: "Hakuna bidhaa zinazolingana. Jaribu maneno machache au ondoa kichujio.",
  didYouMean: "Je, ulimaanisha", categories: "Makundi", allCategories: "Makundi yote", price: "Bei", minPrice: "Bei ya chini", maxPrice: "Bei ya juu",
  inStockOnly: "Zilizopo tu", sortBy: "Panga kwa", apply: "Tumia", clear: "Futa vyote", sortRelevance: "Inayolingana zaidi", sortNewest: "Mpya zaidi", sortPriceAsc: "Bei: ndogo hadi kubwa",
  sortPriceDesc: "Bei: kubwa hadi ndogo", sortName: "Jina A hadi Z", sortPopular: "Zilizonunuliwa zaidi", prev: "← Iliyotangulia", next: "Inayofuata →", pageOf: (a, b) => `Ukurasa ${a} wa ${b}`,
  filters: "Vichujio", resultsFor: (q) => `Matokeo ya “${q}”`,
};

export function shopText(lang: Lang): Dict {
  return lang === "sw" ? SW : (EN as unknown as Dict);
}

const ORDER_EN = {
  pending_payment: "Waiting for payment", payment_processing: "Waiting for M-Pesa confirmation", paid: "Paid. The shop is preparing your order",
  confirmed: "Confirmed", processing: "Being prepared", ready_for_dispatch: "Ready to go", dispatched: "On its way",
  delivered: "Delivered", cancelled: "Cancelled", return_requested: "Return requested", returned: "Returned",
  refund_pending: "Refund in progress", partially_refunded: "Partly refunded", refunded: "Refunded",
} as const;
const ORDER_SW: Record<keyof typeof ORDER_EN, string> = {
  pending_payment: "Inasubiri malipo", payment_processing: "Inasubiri uthibitisho wa M-Pesa", paid: "Imelipwa. Duka linaandaa oda yako",
  confirmed: "Imethibitishwa", processing: "Inaandaliwa", ready_for_dispatch: "Iko tayari kutumwa", dispatched: "Iko njiani",
  delivered: "Imefikishwa", cancelled: "Imeghairiwa", return_requested: "Ombi la kurudisha limetumwa", returned: "Imerudishwa",
  refund_pending: "Marejesho yanashughulikiwa", partially_refunded: "Imerejeshewa sehemu", refunded: "Imerejeshewa pesa",
};
export const orderStatus = (lang: Lang): Record<string, string> => (lang === "sw" ? ORDER_SW : ORDER_EN);

const O_EN = {
  title: (n: string | number) => `Order ${n}`, onlyHere: "We can only show an order on the browser it was placed from. If you paid, the shop will contact you on the number you gave.",
  backShop: "Back to the shop", backShopArrow: "← Back to the shop", subtotal: "Subtotal", discount: "Discount", tax: "Tax", delivery: "Delivery", total: "Total",
  resend: "If no prompt arrived, you can send it again.", payPrompt: "Pay with M-Pesa. You will get a prompt on your phone.",
  phoneCharge: "Phone to charge (leave blank to use the number on the order)", pay: (amt: string) => `Pay ${amt} with M-Pesa`,
  thanks: "Thank you. We have recorded your report.", yourReports: "Your reports", open: "waiting for a reply", replied: "the seller replied, the shop will decide",
  refund: "the shop will refund you", closed: "closed, no refund", seller: "Seller", shop: "Shop", report: "Report a problem with this order",
  wrong: "What went wrong?", which: "Which item? (optional)", whole: "The whole order", tell: "Tell us what happened", send: "Send report",
  checkPhone: "Check your phone and enter your M-Pesa PIN. This page updates by itself.",
} as const;
type ODict = { [K in keyof typeof O_EN]: (typeof O_EN)[K] extends (...a: infer A) => string ? (...a: A) => string : string };
const O_SW: ODict = {
  title: (n) => `Oda ${n}`, onlyHere: "Tunaweza kuonyesha oda kwenye kivinjari ilichowekewa tu. Ikiwa umelipa, duka litawasiliana nawe kupitia namba uliyotoa.",
  backShop: "Rudi dukani", backShopArrow: "← Rudi dukani", subtotal: "Jumla ndogo", discount: "Punguzo", tax: "Kodi", delivery: "Usafirishaji", total: "Jumla",
  resend: "Kama ombi halikufika, unaweza kulituma tena.", payPrompt: "Lipa kwa M-Pesa. Utapata ombi kwenye simu yako.",
  phoneCharge: "Simu ya kukatwa (acha wazi kutumia namba iliyo kwenye oda)", pay: (amt) => `Lipa ${amt} kwa M-Pesa`,
  thanks: "Asante. Tumepokea ripoti yako.", yourReports: "Ripoti zako", open: "inasubiri jibu", replied: "muuzaji amejibu, duka litaamua",
  refund: "duka litakurejeshea pesa", closed: "imefungwa, hakuna marejesho", seller: "Muuzaji", shop: "Duka", report: "Ripoti tatizo kwenye oda hii",
  wrong: "Nini kilienda vibaya?", which: "Bidhaa ipi? (si lazima)", whole: "Oda nzima", tell: "Tueleze kilichotokea", send: "Tuma ripoti",
  checkPhone: "Angalia simu yako na uweke PIN ya M-Pesa. Ukurasa huu hujisasisha wenyewe.",
};
export const orderText = (lang: Lang): ODict => (lang === "sw" ? O_SW : (O_EN as unknown as ODict));

const A_EN = {
  account: "My account", signIn: "Sign in", signUp: "Create account", signOut: "Sign out", email: "Email", password: "Password", name: "Name", phone: "Phone (optional)",
  passwordHint: "At least 10 characters.", noAccount: "New here?", haveAccount: "Already have an account?", forgot: "Forgot your password?", forgotTitle: "Reset your password",
  forgotBody: "Enter your email and we will send you a link to choose a new password.", sendLink: "Send link", sent: "If there is an account with that email, we have sent a link.",
  resetTitle: "Choose a new password", newPassword: "New password", currentPassword: "Current password", save: "Save", saved: "Saved.", profile: "Your details",
  changePassword: "Change password", addresses: "Saved addresses", noAddresses: "No saved addresses yet.", addAddress: "Add an address", label: "Label (Home, Office…)", county: "County", town: "Town",
  street: "Street or building", instructions: "Delivery instructions", remove: "Remove", myOrders: "My orders", noOrders: "No orders yet. Orders you place while signed in appear here.",
  wishlist: "Wishlist", wishlistEmpty: "Nothing saved yet. Use “Save for later” on a product.", saveForLater: "Save for later", saved2: "Saved ✓", removeFromWishlist: "Remove from wishlist",
  signOutEverywhere: "Sign out on all devices", deleteTitle: "Delete my account", deleteBody: "This erases your login, saved addresses and wishlist. The shop keeps its record of past orders.",
  deleteButton: "Delete my account", order: (n: number) => `Order ${n}`, items: "Items", placed: "Placed", signInToSave: "Sign in to save products", backToAccount: "← My account", total: "Total",
  quantity: "Quantity", each: "each", wasPrice: "Was", savePct: (n: number) => `Save ${n}%`, brand: "Brand", manufacturer: "Made by", weight: "Weight", size: "Size (L × W × H)", barcode: "Barcode", specs: "Product details",
  reviews: "Reviews", noReviews: "No reviews yet.", writeReview: "Write a review", yourReview: "Your review", rating: "Rating", reviewTitle: "Title (optional)", reviewBody: "Your review",
  submitReview: "Submit review", deleteReview: "Delete my review", verified: "Verified purchase", reviewPending: "Your review is waiting for the shop to approve it.", reviewRejected: "The shop did not publish your review.",
  reviewOnlyBuyers: "Only shoppers who have bought this product can review it.", signInToReview: "Sign in to review products you have bought.", sellerReply: "Reply from the shop",
  outOf5: (n: number) => `${n} out of 5 stars`, ratingsCount: (n: number) => (n === 1 ? "1 review" : `${n} reviews`), minRating: "Rating", anyRating: "Any rating", stars4: "4 stars and up", stars3: "3 stars and up",
  sortRating: "Best rated", sortHighest: "Highest first", sortLowest: "Lowest first", sortNewestFirst: "Newest first", star: (n: number) => (n === 1 ? "1 star" : `${n} stars`),
} as const;
type ADict = { [K in keyof typeof A_EN]: (typeof A_EN)[K] extends (...a: infer A) => string ? (...a: A) => string : string };
const A_SW: ADict = {
  account: "Akaunti yangu", signIn: "Ingia", signUp: "Fungua akaunti", signOut: "Toka", email: "Barua pepe", password: "Nenosiri", name: "Jina", phone: "Simu (si lazima)",
  passwordHint: "Angalau herufi 10.", noAccount: "Mgeni?", haveAccount: "Tayari una akaunti?", forgot: "Umesahau nenosiri?", forgotTitle: "Weka upya nenosiri",
  forgotBody: "Weka barua pepe yako nasi tutakutumia kiungo cha kuchagua nenosiri jipya.", sendLink: "Tuma kiungo", sent: "Ikiwa kuna akaunti yenye barua pepe hiyo, tumetuma kiungo.",
  resetTitle: "Chagua nenosiri jipya", newPassword: "Nenosiri jipya", currentPassword: "Nenosiri la sasa", save: "Hifadhi", saved: "Imehifadhiwa.", profile: "Taarifa zako",
  changePassword: "Badilisha nenosiri", addresses: "Anwani zilizohifadhiwa", noAddresses: "Bado hakuna anwani zilizohifadhiwa.", addAddress: "Ongeza anwani", label: "Jina la anwani (Nyumbani, Ofisi…)", county: "Kaunti", town: "Mji",
  street: "Barabara au jengo", instructions: "Maelekezo ya uwasilishaji", remove: "Ondoa", myOrders: "Oda zangu", noOrders: "Bado hakuna oda. Oda unazoweka ukiwa umeingia zitaonekana hapa.",
  wishlist: "Orodha ya matamanio", wishlistEmpty: "Bado hujahifadhi kitu. Tumia “Hifadhi kwa baadaye” kwenye bidhaa.", saveForLater: "Hifadhi kwa baadaye", saved2: "Imehifadhiwa ✓", removeFromWishlist: "Ondoa kwenye orodha",
  signOutEverywhere: "Toka kwenye vifaa vyote", deleteTitle: "Futa akaunti yangu", deleteBody: "Hii inafuta kuingia kwako, anwani ulizohifadhi na orodha ya matamanio. Duka linabaki na rekodi ya oda za zamani.",
  deleteButton: "Futa akaunti yangu", order: (n) => `Oda ${n}`, items: "Bidhaa", placed: "Iliwekwa", signInToSave: "Ingia ili kuhifadhi bidhaa", backToAccount: "← Akaunti yangu", total: "Jumla",
  quantity: "Idadi", each: "kila moja", wasPrice: "Ilikuwa", savePct: (n) => `Okoa ${n}%`, brand: "Chapa", manufacturer: "Mtengenezaji", weight: "Uzito", size: "Ukubwa (U × P × K)", barcode: "Msimbo pau", specs: "Maelezo ya bidhaa",
  reviews: "Maoni", noReviews: "Bado hakuna maoni.", writeReview: "Andika maoni", yourReview: "Maoni yako", rating: "Alama", reviewTitle: "Kichwa (si lazima)", reviewBody: "Maoni yako",
  submitReview: "Tuma maoni", deleteReview: "Futa maoni yangu", verified: "Alinunua bidhaa", reviewPending: "Maoni yako yanasubiri duka kuyaidhinisha.", reviewRejected: "Duka halikuchapisha maoni yako.",
  reviewOnlyBuyers: "Ni wanunuzi wa bidhaa hii pekee wanaoweza kuandika maoni.", signInToReview: "Ingia ili uandike maoni kuhusu bidhaa ulizonunua.", sellerReply: "Jibu kutoka kwa duka",
  outOf5: (n) => `Nyota ${n} kati ya 5`, ratingsCount: (n) => (n === 1 ? "Maoni 1" : `Maoni ${n}`), minRating: "Alama", anyRating: "Alama yoyote", stars4: "Nyota 4 na zaidi", stars3: "Nyota 3 na zaidi",
  sortRating: "Zilizopimwa vizuri", sortHighest: "Za juu kwanza", sortLowest: "Za chini kwanza", sortNewestFirst: "Mpya kwanza", star: (n) => `Nyota ${n}`,
};
export const accountText = (lang: Lang): ADict => (lang === "sw" ? A_SW : (A_EN as unknown as ADict));
