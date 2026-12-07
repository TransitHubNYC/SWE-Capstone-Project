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

  // Nearby hotels and businesses. If this fails the map still works, just without those pins.
  useEffect(() => {
    let alive = true;
    setPlaces([]);
    if (show.hotels || show.businesses) {
      const kind = show.hotels && show.businesses ? 'all' : show.hotels ? 'hotels' : 'businesses';
      api(`/api/places/nearby/?kind=${kind}`)
        .then((r) => alive && setPlaces(r.places))
        .catch(() => {});
    }
    return () => {
      alive = false;
    };
  }, [show.hotels, show.businesses]);

  // Search as you type, 300 ms after the last key so we don't call Django on every letter
  useEffect(() => {
    const text = query.trim();
    if (text.length < 2 || (picked && text === picked.name)) {
      setResults([]);
      return undefined;
    }
    let alive = true;
    const timer = setTimeout(() => {
      api(`/api/search/?q=${encodeURIComponent(text)}`)
        .then((r) => alive && setResults(r.results))
        .catch(() => alive && setResults([]));
    }, 300);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [query]);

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

  // A picked result replaces the hotel/business pins, and the map moves to it (one pin = street-level view)
  const pins = useMemo(
    () => (picked
      ? [{ stop_id: picked.id, name: picked.name, lat: picked.lat, lon: picked.lon, route_ids: [], details: [picked.label] }]
      : places.map(placePin)),
    [picked, places],
  );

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
            {results.map((r) => (
              <Pressable key={r.type + r.id} style={s.result} onPress={() => pick(r)} accessibilityRole="button">
                <Text style={s.resultName}>{r.name}</Text>
                <Text style={s.resultLabel}>{r.label}</Text>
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
  resultName: { fontSize: 16, fontWeight: '700', color: colors.text },
  resultLabel: { fontSize: 13, color: '#5f7388', marginTop: 2 },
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