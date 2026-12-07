import { useEffect, useMemo, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { api } from '../api';
import BottomNav from '../BottomNav';
import LeafletMap from '../LeafletMap';
import Weather from '../Weather';
import { colors } from '../theme';
import AIButton from '../AiButton';

const FILTERS = [
  { label: 'All', need: null },
  { label: 'Bikes', need: 'bikes' },
  { label: 'E-bikes', need: 'ebikes' },
  { label: 'Docks', need: 'docks' },
];

const NO_ROUTES = []; // the map redraws when its props change, so keep this one stable

// Pin colour: green = has what you need, amber = none left, grey = offline
function pinColor(st, need) {
  if (!st.available) return '#9aa5b1';
  const count = need === 'docks' ? st.docks : st.bikes;
  return count > 0 ? '#5cb85c' : '#e0a030';
}

export default function BikeLocations({ go }) {
  const [need, setNeed] = useState(null);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    setData(null);
    setError('');
    api('/api/bikes/nearby/' + (need ? `?need=${need}` : ''))
      .then(setData)
      .catch((e) => setError(e.message));
  }, [need]);

  // Same shape the transit map uses, plus `details` (popup lines) and `color` (pin colour)
  const pins = useMemo(
    () =>
      data
        ? data.stations.map((st) => ({
            stop_id: st.station_id,
            name: st.name,
            lat: st.lat,
            lon: st.lon,
            route_ids: [],
            color: pinColor(st, need),
            details: st.available
              ? [`${st.bikes} bikes (${st.ebikes} e-bikes)`, `${st.docks} docks`, `${st.walk_minutes} min walk`]
              : ['Offline right now', `${st.walk_minutes} min walk`],
          }))
        : [],
    [data, need]
  );

  return (
    <View style={{ flex: 1 }}>
      <ScrollView>
        <View style={s.header}>
          <Pressable onPress={() => go('more')} accessibilityRole="button" accessibilityLabel="Back to settings">
            <Text style={s.back}>{'\u2190'} Bike Locations</Text>
          </Pressable>

          <View style={s.route}>
            <Text style={s.routeText}>
              <Text style={s.routeLabel}>From</Text>: Current Location
            </Text>
            <Text style={s.routeText}>
              <Text style={s.routeLabel}>To</Text>: Closest Bicycle Location
            </Text>
          </View>

          <TextInput
            style={s.search}
            placeholder="Search for a route, stop, or location..."
            placeholderTextColor="#5f7388"
          />
        </View>

        <View style={s.filters}>
          {FILTERS.map((f) => (
            <Pressable
              key={f.label}
              onPress={() => setNeed(f.need)}
              style={[s.chip, need === f.need && s.chipOn]}
              accessibilityRole="button"
              accessibilityLabel={`Show ${f.label}`}
            >
              <Text style={[s.chipText, need === f.need && s.chipTextOn]}>{f.label}</Text>
            </Pressable>
          ))}
        </View>

        <View style={s.map}>
          {data && pins.length ? (
            <LeafletMap stops={pins} routes={NO_ROUTES} style={{ flex: 1, alignSelf: 'stretch' }} />
          ) : (
            <View style={s.mapMsg}>
              <Text style={s.msg}>
                {error || (!data ? 'Loading map...' : 'No stations to show on the map.')}
              </Text>
            </View>
          )}
          <Weather />
        </View>

        <View style={s.list}>
          {!data && !error ? <Text style={s.msg}>Loading...</Text> : null}
          {data && data.stations.length === 0 ? <Text style={s.msg}>No stations found nearby.</Text> : null}
          {data &&
            data.stations.map((st) => (
              <View key={st.station_id} style={s.card}>
                <Text style={s.name}>{st.name}</Text>
                <Text style={s.dist}>{st.walk_minutes} min walk ({st.distance_m} m)</Text>
                {st.available ? (
                  <Text style={s.counts}>
                    {st.bikes} bikes ({st.ebikes} e-bikes) {'\u2022'} {st.docks} docks
                    {st.low_bikes ? '  \u2022 Low on bikes' : ''}
                    {st.low_docks ? '  \u2022 Low on docks' : ''}
                  </Text>
                ) : (
                  <Text style={s.offline}>Offline right now</Text>
                )}
              </View>
            ))}
          {data && data.is_stale ? <Text style={s.stale}>Availability may be out of date.</Text> : null}
        </View>
      </ScrollView>

      <Pressable style={s.nearbyStops} onPress={() => go('stops')}>
        <Text style={s.nearbyStopsText}>Nearby Stops</Text>
      </Pressable>

      <AIButton top={205} onPress={() => go('ai')} />
      <BottomNav active="more" go={go} />
    </View>
  );
}

const s = StyleSheet.create({
  header: { backgroundColor: colors.navy, paddingTop: 20, paddingHorizontal: 22, paddingBottom: 16 },
  back: { color: colors.sky, fontSize: 24, fontWeight: '700', marginBottom: 12 },
  route: { marginBottom: 14 },
  routeText: { color: colors.sky, fontSize: 20 },
  routeLabel: { fontWeight: '800' },
  search: {
    height: 42, borderRadius: 21, borderWidth: 1, borderColor: '#0b1a2e',
    backgroundColor: colors.sky, paddingHorizontal: 14, fontSize: 16, color: colors.text,
  },
  filters: { flexDirection: 'row', gap: 8, paddingHorizontal: 14, paddingVertical: 10, backgroundColor: colors.sky },
  chip: { paddingHorizontal: 14, paddingVertical: 6, borderRadius: 16, borderWidth: 1, borderColor: '#2c4262' },
  chipOn: { backgroundColor: '#2c4262' },
  chipText: { fontSize: 16, fontWeight: '700', color: '#2c4262' },
  chipTextOn: { color: '#ffffff' },
  map: { height: 320, backgroundColor: colors.sky },
  mapMsg: { flex: 1, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 20 },
  list: { backgroundColor: colors.sky, padding: 14, minHeight: 200 },
  card: { backgroundColor: '#ffffff', borderRadius: 14, padding: 14, marginBottom: 10 },
  name: { fontSize: 18, fontWeight: '800', color: '#2c4262' },
  dist: { fontSize: 15, color: '#4f6267', marginTop: 2 },
  counts: { fontSize: 16, fontWeight: '700', color: '#000000', marginTop: 6 },
  offline: { fontSize: 16, fontWeight: '700', color: '#a33', marginTop: 6 },
  msg: { fontSize: 18, color: '#000000', textAlign: 'center', paddingVertical: 20 },
  stale: { fontSize: 14, color: '#4f6267', textAlign: 'center', marginTop: 4 },
  nearbyStops: {
    height: 50,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#d3f2ca',
    borderTopWidth: 1,
    borderBottomWidth: 1,
    borderColor: 'rgba(3, 31, 56, 0.1)',
  },
  nearbyStopsText: { fontSize: 24, fontWeight: '700', color: '#2c4262' },
});