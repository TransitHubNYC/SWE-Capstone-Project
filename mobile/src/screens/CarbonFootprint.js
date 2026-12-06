import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import BottomNav from '../BottomNav';
import { colors } from '../theme';
import AIButton from '../AiButton';
import { api } from '../api';

export default function CarbonFootprint({ go, session }) {
  const [footprint, setFootprint] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    api('/api/footprint/', { token: session?.token })
      .then(setFootprint)
      .catch((e) => setError(e.message));
  }, [session?.token]);

  const hasChange = footprint && footprint.changePercent != null;
  const lower = hasChange && footprint.changePercent < 0;
  const change = hasChange ? Math.abs(footprint.changePercent) : 0;

  return (
    <View style={{ flex: 1 }}>
      <View style={s.header}>
        <Pressable onPress={() => go('more')} accessibilityRole="button" accessibilityLabel="Back to settings">
          <Text style={s.back}>{'\u2190'} Carbon Footprint</Text>
        </Pressable>
      </View>

      <View style={s.body}>
        <View style={s.card}>
          <Text style={s.cardTitle}>Your Carbon Footprint</Text>

          {error ? (
            <Text style={s.change}>{error}</Text>
          ) : !footprint ? (
            <Text style={s.change}>Loading...</Text>
          ) : (
            <>
              <Text style={s.amountRow}>
                <Text style={s.amount}>{footprint.amount} </Text>
                <Text style={s.unit}>{footprint.unit} / {footprint.period}</Text>
              </Text>

              {hasChange && (
                <Text style={s.change}>
                  {lower ? '\u2193' : '\u2191'} {change}% {lower ? 'lower' : 'higher'} than last {footprint.period}
                </Text>
              )}
            </>
          )}
        </View>
      </View>

      <AIButton top={90} onPress={() => go('ai')} />
      <BottomNav active="more" go={go} />
    </View>
  );
}

const s = StyleSheet.create({
  header: { backgroundColor: colors.navy, paddingTop: 20, paddingHorizontal: 22, paddingBottom: 24 },
  back: { color: colors.sky, fontSize: 24, fontWeight: '700' },
  body: { flex: 1, backgroundColor: colors.sky, paddingHorizontal: 18, justifyContent: 'center' },
  card: {
    minHeight: 231,
    borderRadius: 30,
    backgroundColor: '#2c4262',
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 24,
    paddingVertical: 24,
  },
  cardTitle: { color: '#ffffff', fontSize: 24, fontWeight: '800', textAlign: 'center', marginBottom: 14 },
  amountRow: { color: '#ffffff', textAlign: 'center', marginBottom: 14 },
  amount: { fontSize: 40, fontWeight: '800' },
  unit: { fontSize: 24, fontWeight: '800' },
  change: { color: '#ffffff', fontSize: 20, fontWeight: '800', textAlign: 'center' },
});