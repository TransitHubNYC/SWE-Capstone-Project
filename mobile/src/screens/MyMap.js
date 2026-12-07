import { useEffect, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { api } from '../api';
import BottomNav from '../BottomNav';
import LeafletMap from '../LeafletMap';
import Top from '../Top';
import { colors } from '../theme';

export default function MyMap({ go, session }) {
  const [data, setData] = useState(null);
  const [routeId, setRouteId] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function loadMap() {
    setError('');
    try {
      setData(await api('/api/my-routes/', { token: session.token }));
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadMap();
  }, [session.token]);

  async function addRoute(value = routeId) {
    const selected = value.trim().toUpperCase();
    if (!selected || busy) return;
    setBusy(true);
    setError('');
    try {
      setData(await api('/api/my-routes/', {
        method: 'POST',
        body: { route_id: selected },
        token: session.token,
      }));
      setRouteId('');
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function removeRoute(id) {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      setData(await api(`/api/my-routes/${encodeURIComponent(id)}/`, {
        method: 'DELETE',
        token: session.token,
      }));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  const selectedIds = (data ? data.routes : []).map((route) => route.route_id);
  const availableRoutes = data
    ? data.available_routes.filter((route) => !selectedIds.includes(route.route_id))
    : [];

  return (
    <View style={s.screen}>
      <ScrollView>
        <Top title="My Route Map" bg="#2c4262" color="#cbeaf3" onBack={() => go('more')} />
        <View style={s.content}>
          <Text style={s.description}>Add subway lines and LIRR branches to build a map that is saved to your account.</Text>
          <View style={s.addRow}>
            <TextInput
              style={s.input}
              value={routeId}
              onChangeText={setRouteId}
              placeholder="Enter a line or branch (e.g. A or Babylon)"
              placeholderTextColor="#718096"
              autoCapitalize="characters"
              accessibilityLabel="Subway line or LIRR branch"
              onSubmitEditing={() => addRoute()}
              returnKeyType="done"
            />
            <Pressable
              style={[s.addButton, busy && s.disabled]}
              onPress={() => addRoute()}
              disabled={busy}
              accessibilityRole="button"
            >
              <Text style={s.addButtonText}>{busy ? 'Saving...' : 'Add'}</Text>
            </Pressable>
          </View>
          {availableRoutes.length > 0 ? (
            <View style={s.routeOptions}>
              {availableRoutes.map((route) => (
                <Pressable
                  key={route.route_id}
                  style={[s.routeOption, { borderColor: route.color }]}
                  onPress={() => addRoute(route.route_id)}
                  disabled={busy}
                  accessibilityRole="button"
                  accessibilityLabel={`Add route ${route.short_name}`}
                >
                  <Text style={[s.routeOptionText, { color: route.color }]}>{route.short_name}</Text>
                </Pressable>
              ))}
            </View>
          ) : null}
          {error ? <Text style={s.error}>{error}</Text> : null}
          {error && !data ? (
            <Pressable
              onPress={() => {
                setLoading(true);
                loadMap();
              }}
              accessibilityRole="button"
            >
              <Text style={s.retry}>Try again</Text>
            </Pressable>
          ) : null}
          {loading && !data ? <Text style={s.message}>Loading your map...</Text> : null}

          <View style={s.map}>
            <LeafletMap
              stops={data ? data.stops : []}
              routes={data ? data.routes : []}
              style={{ flex: 1, alignSelf: 'stretch' }}
            />
          </View>

          <Text style={s.sectionTitle}>Your routes</Text>
          {!loading && data && data.routes.length === 0 ? (
            <Text style={s.message}>No routes saved yet. Enter a route or choose one above to add it to your map.</Text>
          ) : null}
          {(data ? data.routes : []).map((route) => {
            const alerts = data.alerts.filter((alert) => alert.route_ids.includes(route.route_id));
            return (
              <View key={route.route_id} style={s.routeCard}>
                <View style={s.routeHeading}>
                  <View style={[s.routeBadge, { backgroundColor: route.color }]}>
                    {/* LIRR branch names are too long for the circle (the name is already beside it), so it just says LIRR */}
                    {route.route_id.startsWith('lirr-') ? (
                      <Text style={[s.routeBadgeSmall, { color: route.text_color }]}>LIRR</Text>
                    ) : (
                      <Text style={[s.routeBadgeText, { color: route.text_color }]}>{route.short_name}</Text>
                    )}
                  </View>
                  <View style={s.routeDetails}>
                    <Text style={s.routeName}>{route.name}</Text>
                    <Text style={s.routeMeta}>
                      {route.stop_count} stations{route.directions.length ? ` · ${route.directions.join(' / ')}` : ''}
                    </Text>
                  </View>
                  <Pressable
                    onPress={() => removeRoute(route.route_id)}
                    disabled={busy}
                    accessibilityRole="button"
                    accessibilityLabel={`Remove route ${route.short_name}`}
                  >
                    <Text style={s.remove}>Remove</Text>
                  </Pressable>
                </View>
                {alerts.map((alert) => (
                  <View key={alert.alert_id} style={s.alert}>
                    <Text style={s.alertTitle}>{alert.header}</Text>
                    {alert.description ? <Text style={s.alertDescription}>{alert.description}</Text> : null}
                  </View>
                ))}
              </View>
            );
          })}
          {data && selectedIds.length > 0 && data.alerts.length === 0 ? (
            <Text style={s.message}>No active service alerts for your routes.</Text>
          ) : null}
        </View>
      </ScrollView>
      <BottomNav active="more" go={go} />
    </View>
  );
}

const s = StyleSheet.create({
  screen: { flex: 1, backgroundColor: '#ffffff' },
  content: { padding: 16 },
  description: { color: colors.text, fontSize: 16, marginBottom: 14 },
  addRow: { flexDirection: 'row', marginBottom: 10 },
  input: {
    flex: 1, minWidth: 0, height: 46, borderWidth: 1, borderColor: '#aab8c5', borderRadius: 6,
    paddingHorizontal: 12, color: colors.text, fontSize: 16,
  },
  addButton: {
    marginLeft: 8, minWidth: 68, alignItems: 'center', justifyContent: 'center',
    backgroundColor: '#2c4262', borderRadius: 6, paddingHorizontal: 14,
  },
  addButtonText: { color: '#ffffff', fontWeight: '700', fontSize: 16 },
  disabled: { opacity: 0.6 },
  routeOptions: { flexDirection: 'row', flexWrap: 'wrap', marginBottom: 10 },
  routeOption: {
    minWidth: 38, height: 36, alignItems: 'center', justifyContent: 'center',
    borderWidth: 2, borderRadius: 18, marginRight: 7, marginBottom: 6, paddingHorizontal: 9,
  },
  routeOptionText: { fontWeight: '700' },
  error: { color: '#8c1d18', backgroundColor: '#fde8e6', padding: 10, marginBottom: 10 },
  retry: { color: '#2c4262', fontWeight: '700', paddingVertical: 8 },
  message: { color: colors.text, fontSize: 15, paddingVertical: 10 },
  map: { height: 340, overflow: 'hidden', borderRadius: 8, backgroundColor: '#cbeaf3' },
  sectionTitle: { color: colors.text, fontSize: 21, fontWeight: '700', marginTop: 18, marginBottom: 10 },
  routeCard: { borderWidth: 1, borderColor: '#d5dde6', borderRadius: 8, padding: 12, marginBottom: 10 },
  routeHeading: { flexDirection: 'row', alignItems: 'center' },
  routeBadge: { width: 38, height: 38, borderRadius: 19, alignItems: 'center', justifyContent: 'center' },
  routeBadgeSmall: { fontWeight: '700', fontSize: 11 },
  routeDetails: { flex: 1, paddingHorizontal: 10 },
  routeName: { color: colors.text, fontSize: 16, fontWeight: '700' },
  routeMeta: { color: '#5f7388', fontSize: 13, marginTop: 3 },
  remove: { color: '#9f2525', fontWeight: '700', padding: 6 },
  alert: { borderTopWidth: 1, borderColor: '#eadc98', marginTop: 10, paddingTop: 8 },
  alertTitle: { color: '#6f5612', fontWeight: '700' },
  alertDescription: { color: colors.text, marginTop: 3 },
});
