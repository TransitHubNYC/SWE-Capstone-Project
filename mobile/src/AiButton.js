import { Pressable, StyleSheet, Text } from 'react-native';

export default function AIButton({ onPress }) {
  return (
    <Pressable
      style={s.button}
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel="Open chatbot"
    >
      <Text style={s.icon}>{'\u{1F916}'}</Text>
    </Pressable>
  );
}

const s = StyleSheet.create({
  button: {
    position: 'absolute',
    top: 48,
    right: 12,
    width: 52,
    height: 52,
    borderRadius: 26,
    backgroundColor: '#ffffff',
    borderWidth: 1,
    borderColor: 'rgba(3, 31, 56, 0.1)',
    alignItems: 'center',
    justifyContent: 'center',
    zIndex: 100,
    elevation: 8,
  },
  icon: { fontSize: 28 },
});