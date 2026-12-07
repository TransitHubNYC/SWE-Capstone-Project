import { useEffect, useMemo, useState } from 'react';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import { api } from '../api';
import BottomNav from '../BottomNav';
import Weather from '../Weather';
import { colors } from '../theme';
import LeafletMap from '../LeafletMap';
import { BUSINESS_COLOR, HOTEL_COLOR, placePin } from '../places';

const tiles = [
  { label: 'My Route Map', bg: '#d3f2ca', to: 'mymap' },
  { label: 'Plan a Trip', bg: '#d0e0f8', to: 'plan' },
  { label: 'Nearby Stops', bg: '#d3f2ca', to: 'stops' },
  { label: 'Real-Time Updates', bg: '#f5e0f2', to: 'updates', small: true },
];

// Where distances are measured from when the rider's location isn't available (same default as the backend)
const TIMES_SQUARE = { lat: 40.7553, lon: -73.9871 };

// "0.4 mi" (shown next to each result's name)
function milesText(r) {
  const miles = r.distance_m / 1609.34;
  return miles < 0.1 ? '< 0.1 mi' : `${miles.toFixed(1)} mi`;
}

// "0.4 mi · 8 min walk"; just the miles once it's too far to walk (shown in the map pin's popup)
function distanceText(r) {
  return r.walk_minutes <= 30 ? `${milesText(r)} · ${r.walk_minutes} min walk` : milesText(r);
}

const PICKED_COLOR = '#d64545'; // the search result's pin, so it stands out from the hotel/business pins

const NO_ROUTES = []; // the map redraws when its props change, so keep this one stable

const LAYERS = [
  { key: 'hotels', label: 'Hotels', color: HOTEL_COLOR },
  { key: 'businesses', label: 'Businesses', color: BUSINESS_COLOR },
];

export default function Home({ go, session, setSession }) {
  const [soon, setSoon] = useState('');
  const [show, setShow] = useState({ hotels: true, businesses: true });
  const [places, setPlaces] = useState([]);
  const [query, setQuery] = useState('');
  const [results, setResults] = useState([]);
  const [picked, setPicked] = useState(null); // the search result shown on the map, if any
  const [here, setHere] = useState(null); // the rider's location, if they allow it

  // In the browser this asks the rider once; if they say no (or the phone build has no geolocation),
  // search distances are measured from Times Square instead.
  useEffect(() => {
    if (typeof navigator === 'undefined' || !navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition(
      (pos) => setHere({ lat: pos.coords.latitude, lon: pos.coords.longitude }),
      () => {},
      { timeout: 8000, maximumAge: 5 * 60 * 1000 },
    );
  }, []);

  // Hotels and businesses around whatever the map is showing: the picked search result, else the rider, else Times Square
  const center = picked || here || TIMES_SQUARE;

  // Nearby hotels and businesses. If this fails the map still works, just without those pins.
  useEffect(() => {
    let alive = true;
    setPlaces([]);
    if (show.hotels || show.businesses) {
      const kind = show.hotels && show.businesses ? 'all' : show.hotels ? 'hotels' : 'businesses';
      api(`/api/places/nearby/?kind=${kind}&lat=${center.lat}&lon=${center.lon}`)
        .then((r) => alive && setPlaces(r.places))
        .catch(() => {});
    }
    return () => {
      alive = false;
    };
  }, [show.hotels, show.businesses, center.lat, center.lon]);

  // Search as you type, 300 ms after the last key so we don't call Django on every letter
  useEffect(() => {
    const text = query.trim();
    if (text.length < 2 || (picked && text === picked.name)) {
      setResults([]);
      return undefined;
    }
    let alive = true;
    const from = here || TIMES_SQUARE;
    const timer = setTimeout(() => {
      api(`/api/search/?q=${encodeURIComponent(text)}&lat=${from.lat}&lon=${from.lon}`)
        .then((r) => alive && setResults(r.results))
        .catch(() => alive && setResults([]));
    }, 300);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [query, here]);

  function pick(result) {
    setPicked(result);
    setQuery(result.name);
    setResults([]);
  }

  function clearSearch() {
    setPicked(null);
    setQuery('');
    setResults([]);
  }

    // The picked result gets a red pin, with the hotels and businesses around it (the map fits them all)
  const pins = useMemo(() => {
    const around = places.map(placePin);
    if (!picked) return around;
    const pin = { stop_id: picked.id, name: picked.name, lat: picked.lat, lon: picked.lon, route_ids: [],
      color: PICKED_COLOR, big: true, details: [picked.label, distanceText(picked)] };
    return [pin, ...around.filter((p) => p.stop_id !== picked.id)];
  }, [picked, places]);

  async function logout() {
    try {
      await api('/api/logout/', { method: 'POST', token: session && session.token });
    } catch (e) {}
    setSession(null);
    go('welcome');
  }

  return (
    <View style={{ flex: 1 }}>
      <View style={s.header}>
        <View style={s.topRow}>
          <Text style={s.greeting}>Hi, {session && session.user.display_name}</Text>
        </View>
        <View>
          <TextInput
            style={s.search}
            value={query}
            onChangeText={(text) => {
              setQuery(text);
              if (picked) setPicked(null);
            }}
            placeholder="Search for a station or place..."
            placeholderTextColor="#4f6267"
            accessibilityLabel="Search for a station or place"
          />
          {query ? (
            <Pressable style={s.clear} onPress={clearSearch} accessibilityRole="button" accessibilityLabel="Clear search">
              <Text style={s.clearText}>✕</Text>
            </Pressable>
          ) : null}
        </View>
        {results.length ? (
          <View style={s.results}>
            {!here ? <Text style={s.resultsNote}>Distances from Times Square</Text> : null}
            {results.map((r) => (
              <Pressable key={r.type + r.id} style={s.result} onPress={() => pick(r)} accessibilityRole="button">
                <View style={s.resultTop}>
                  <Text style={s.resultName} numberOfLines={1}>{r.name}</Text>
                  <Text style={s.resultDistance}>{milesText(r)}</Text>
                </View>
                <Text style={s.resultLabel}>
                  {r.label}{r.walk_minutes <= 30 ? ` · ${r.walk_minutes} min walk` : ''}
                </Text>
              </Pressable>
            ))}
          </View>
        ) : null}
      </View>

      <View style={s.map}>
        <LeafletMap stops={pins} routes={NO_ROUTES} style={{ flex: 1, alignSelf: 'stretch' }} />
        <View style={s.layers}>
          {LAYERS.map((l) => (
            <Pressable
              key={l.key}
              onPress={() => setShow((prev) => ({ ...prev, [l.key]: !prev[l.key] }))}
              style={[s.chip, show[l.key] && { backgroundColor: l.color, borderColor: l.color }]}
              accessibilityRole="button"
              accessibilityState={{ selected: show[l.key] }}
              accessibilityLabel={`${show[l.key] ? 'Hide' : 'Show'} ${l.label}`}
            >
              <Text style={[s.chipText, show[l.key] && s.chipTextOn]}>{l.label}</Text>
            </Pressable>
          ))}
        </View>
        <Weather />
      </View>

      {soon ? <Text style={s.soon}>{soon}</Text> : null}
      <View style={s.grid}>
        {tiles.map((t) => (
          <Pressable
            key={t.label}
            style={[s.tile, { backgroundColor: t.bg }]}
            onPress={() => (t.to ? go(t.to) : setSoon(t.label + ' is coming in the next sprint.'))}
          >
            <Text style={[s.tileText, t.small && { fontSize: 20 }]}>{t.label}</Text>
          </Pressable>
        ))}
      </View>

      <BottomNav active="home" go={go} />
    </View>
  );
}

const s = StyleSheet.create({
  header: {
    zIndex: 10, backgroundColor: '#2c4262', paddingTop: 20, paddingHorizontal: 22, paddingBottom: 16,
    borderWidth: 1, borderColor: 'rgba(3, 31, 56, 0.1)',
  },
  topRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14 },
  greeting: { color: colors.white, fontSize: 18 },
  search: {
    height: 42, borderRadius: 30, borderWidth: 1, borderColor: 'rgba(3, 31, 56, 0.1)',
    backgroundColor: '#cbeaf3', paddingHorizontal: 16, fontSize: 16, color: colors.text,
  },
  clear: { position: 'absolute', right: 6, top: 0, height: 42, paddingHorizontal: 10, justifyContent: 'center' },
  clearText: { fontSize: 18, color: '#2c4262' },
  // Floats over the map instead of pushing it down
  results: {
    position: 'absolute', top: '100%', left: 22, right: 22, backgroundColor: '#ffffff', borderRadius: 10,
    borderWidth: 1, borderColor: '#d5dde6', elevation: 6,
  },
  result: { paddingVertical: 9, paddingHorizontal: 14, borderBottomWidth: 1, borderColor: '#eef2f6' },
  resultTop: { flexDirection: 'row', alignItems: 'center' },
  resultName: { flex: 1, fontSize: 16, fontWeight: '700', color: colors.text },
  resultLabel: { fontSize: 13, color: '#5f7388', marginTop: 2 },
  resultDistance: { fontSize: 14, color: '#2c4262', fontWeight: '700', marginLeft: 10 },
  resultsNote: { fontSize: 12, color: '#5f7388', paddingHorizontal: 14, paddingTop: 6 },
  map: { flex: 1, backgroundColor: '#cbeaf3' },
  layers: { position: 'absolute', left: 10, bottom: 10, flexDirection: 'row', gap: 8 },
  chip: {
    paddingHorizontal: 12, paddingVertical: 5, borderRadius: 16, borderWidth: 1, borderColor: '#2c4262',
    backgroundColor: '#ffffff',
  },
  chipText: { fontSize: 15, fontWeight: '700', color: '#2c4262' },
  chipTextOn: { color: '#ffffff' },
  soon: { textAlign: 'center', color: colors.text, backgroundColor: '#ffffff', padding: 8 },
  grid: {
    flexDirection: 'row', flexWrap: 'wrap', backgroundColor: '#ffffff', padding: 8,
    borderWidth: 1, borderColor: 'rgba(44, 66, 98, 0.1)',
  },
  tile: {
    width: '48%', margin: '1%', height: 102, borderRadius: 10, borderWidth: 1, borderColor: 'rgba(3, 31, 56, 0.1)',
    alignItems: 'center', justifyContent: 'center',
  },
  tileText: { fontSize: 24, fontWeight: '700', color: '#2c4262', textAlign: 'center' },
});