// Hotel and business pins for the map screens. Pins use the same shape as transit stops,
// plus `details` (popup lines) and `color` (pin colour).
export const HOTEL_COLOR = '#7a52c7';
export const BUSINESS_COLOR = '#2f74b5';

const CATEGORY_LABELS = {
  hotel: 'Hotel', hostel: 'Hostel', motel: 'Motel', bnb: 'B&B', restaurant: 'Restaurant', cafe: 'Cafe',
  attraction: 'Attraction', park: 'Park', shopping: 'Shopping', grocery: 'Grocery', pharmacy: 'Pharmacy',
  atm: 'ATM', other: 'Other',
};

// Popup text for a hotel or business: category, rating and price, whether it is open, and the walk
export function placeLines(p) {
  const lines = [(CATEGORY_LABELS[p.category] || 'Place') + (p.neighborhood ? ` • ${p.neighborhood}` : '')];
  const bits = [];
  if (p.rating != null) bits.push(`★ ${p.rating}`);
  if (p.price_level) bits.push('$'.repeat(p.price_level));
  if (bits.length) lines.push(bits.join('  '));
  if (p.open_now === true) lines.push('Open now');
  if (p.open_now === false) lines.push('Closed now');
  lines.push(`${p.walk_minutes} min walk`);
  return lines;
}

export function placePin(p) {
  return {
    stop_id: p.id,
    name: p.name,
    lat: p.lat,
    lon: p.lon,
    route_ids: [],
    color: p.kind === 'hotel' ? HOTEL_COLOR : BUSINESS_COLOR,
    details: placeLines(p),
  };
}
