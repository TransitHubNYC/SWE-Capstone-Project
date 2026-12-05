import { useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import LeafletMap from '../LeafletMap';
import { colors } from '../theme';

const sampleRoutes = [
  {
    route_id: '1',
    short_name: '1',
    name: 'Broadway - 7 Avenue Local',
    color: '#EE352E',
    text_color: '#FFFFFF',
    directions: ['Uptown', 'Downtown'],
    stops: ['Times Sq - 42 St', '34 St - Penn Station', '14 St'],
    lines: [[[-74.00020, 40.73783], [-73.99106, 40.75037], [-73.98714, 40.75529]]],
  },
  {
    route_id: 'A',
    short_name: 'A',
    name: '8 Avenue Express',
    color: '#0039A6',
    text_color: '#FFFFFF',
    directions: ['Uptown', 'Downtown'],
    stops: ['W 4 St - Washington Sq', '34 St - Penn Station', '42 St - Port Authority'],
    lines: [[[-74.00057, 40.73225], [-73.99339, 40.75228], [-73.98973, 40.75731]]],
  },
];

const sampleStops = [
  { stop_id: '127', name: 'Times Sq - 42 St', lat: 40.75529, lon: -73.98714, route_ids: ['1'], accessible: true },
  { stop_id: '128', name: '34 St - Penn Station', lat: 40.75037, lon: -73.99106, route_ids: ['1'], accessible: true },
  { stop_id: '132', name: '14 St', lat: 40.73783, lon: -74.00020, route_ids: ['1'], accessible: true },
  { stop_id: 'A27', name: '42 St - Port Authority Bus Terminal', lat: 40.75731, lon: -73.98973, route_ids: ['A'], accessible: true },
  { stop_id: 'A28', name: '34 St - Penn Station', lat: 40.75228, lon: -73.99339, route_ids: ['A'], accessible: true },
  { stop_id: 'A32', name: 'W 4 St - Washington Sq', lat: 40.73225, lon: -74.00057, route_ids: ['A'], accessible: true },
];

export default function MapPreview({ go }) {
  const [selectedIds, setSelectedIds] = useState(['1']);
  const routes = sampleRoutes.filter((route) => selectedIds.includes(route.route_id));
  const stops = sampleStops
    .filter((stop) => stop.route_ids.some((id) => selectedIds.includes(id)))
    .map((stop) => ({ ...stop, route_ids: stop.route_ids.filter((id) => selectedIds.includes(id)) }));
  const availableRoutes = sampleRoutes.filter((route) => !selectedIds.includes(route.route_id));

  function addRoute(routeId) {
    setSelectedIds((current) => current.includes(routeId) ? current : [...current, routeId]);
  }

  function removeRoute(routeId) {
    setSelectedIds((current) => current.filter((id) => id !== routeId));
  }

  return (
    <View style={s.screen}>
      <View style={s.header}>
        <Pressable onPress={() => go('welcome')} accessibilityRole="button" accessibilityLabel="Back to welcome">
          <Text style={s.back}>{'\u2190'} Back</Text>
        </Pressable>
        <Text style={s.title}>Preview Your Route Map</Text>
        <Text style={s.description}>Add or remove sample subway lines to see how your personal map works.</Text>
      </View>
      <ScrollView contentContainerStyle={s.content}>
        <View style={s.controls}>
          <Text style={s.sectionTitle}>Add a route</Text>
          {availableRoutes.length ? (
            <View style={s.routeOptions}>
              {availableRoutes.map((route) => (
                <Pressable
                  key={route.route_id}
                  style={[s.routeOption, { borderColor: route.color }]}
                  onPress={() => addRoute(route.route_id)}
                  accessibilityRole="button"
                  accessibilityLabel={`Add route ${route.short_name}`}
                >
                  <Text style={[s.routeOptionText, { color: route.color }]}>{route.short_name}  +</Text>
                </Pressable>
              ))}
            </View>
          ) : <Text style={s.note}>All sample routes are on the map.</Text>}
        </View>

        <View style={s.map}>
          <LeafletMap stops={stops} routes={routes} style={{ flex: 1, alignSelf: 'stretch' }} />
        </View>

        <Text style={s.sectionTitle}>Routes on this map</Text>
        {routes.length ? routes.map((route) => (
          <View key={route.route_id} style={s.routeCard}>
            <View style={s.routeHeading}>
              <View style={[s.routeBadge, { backgroundColor: route.color }]}>
                <Text style={[s.routeBadgeText, { color: route.text_color }]}>{route.short_name}</Text>
              </View>
              <View style={s.routeDetails}>
                <Text style={s.routeName}>{route.name}</Text>
                <Text style={s.routeMeta}>
                  {route.stops.length} sample stations {'\u00B7'} {route.directions.join(' / ')}
                </Text>
              </View>
              <Pressable
                onPress={() => removeRoute(route.route_id)}
                accessibilityRole="button"
                accessibilityLabel={`Remove route ${route.short_name}`}
              >
                <Text style={s.remove}>Remove</Text>
              </Pressable>
            </View>
          </View>
        )) : <Text style={s.note}>No routes selected. Add a line to preview it on the map.</Text>}

        <Text style={s.note}>
          This is sample map data. Sign in to save your own routes and view current MTA service information.
        </Text>
        <Pressable onPress={() => go('login')} style={s.signIn} accessibilityRole="button">
          <Text style={s.signInText}>Log in to save routes</Text>
        </Pressable>
      </ScrollView>
    </View>
  );
}

const s = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.sky },
  header: { backgroundColor: colors.navy, paddingTop: 24, paddingHorizontal: 20, paddingBottom: 16 },
  back: { color: colors.white, fontSize: 16, marginBottom: 14 },
  title: { color: colors.white, fontSize: 23, fontWeight: '700' },
  description: { color: colors.white, fontSize: 15, marginTop: 6 },
  content: { padding: 14, paddingBottom: 28 },
  controls: { marginBottom: 10 },
  sectionTitle: { color: colors.navy, fontSize: 19, fontWeight: '700', marginBottom: 8 },
  routeOptions: { flexDirection: 'row', flexWrap: 'wrap' },
  routeOption: {
    borderWidth: 2, borderRadius: 18, paddingHorizontal: 12, paddingVertical: 7,
    marginRight: 8, marginBottom: 6, backgroundColor: colors.white,
  },
  routeOptionText: { fontWeight: '700' },
  map: { height: 330, overflow: 'hidden', borderRadius: 8, backgroundColor: colors.white },
  routeCard: { borderWidth: 1, borderColor: '#d5dde6', borderRadius: 8, padding: 10, marginBottom: 8, backgroundColor: colors.white },
  routeHeading: { flexDirection: 'row', alignItems: 'center' },
  routeBadge: { width: 38, height: 38, borderRadius: 19, alignItems: 'center', justifyContent: 'center' },
  routeBadgeText: { fontWeight: '700', fontSize: 15 },
  routeDetails: { flex: 1, paddingHorizontal: 10 },
  routeName: { color: colors.text, fontSize: 15, fontWeight: '700' },
  routeMeta: { color: '#5f7388', fontSize: 13, marginTop: 3 },
  remove: { color: '#9f2525', fontWeight: '700', padding: 6 },
  note: { color: colors.text, fontSize: 14, marginTop: 10 },
  signIn: { marginTop: 12, backgroundColor: colors.navy, alignSelf: 'flex-start', borderRadius: 6, paddingHorizontal: 14, paddingVertical: 10 },
  signInText: { color: colors.white, fontWeight: '700' },
});
