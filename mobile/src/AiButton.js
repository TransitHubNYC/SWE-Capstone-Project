import { Pressable, StyleSheet, Text } from 'react-native';

// AI assistant button; use inline for a header position or the default floating position.
export default function AIButton({ top = 140, onPress = () => {}, inline = false }) {
  return (
    <Pressable
      style={[s.button, inline ? s.inline : { top }]}
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel="AI assistant"
    >
      <Text style={s.icon}>{'\u{1F916}'}</Text>
    </Pressable>
  );
}

const s = StyleSheet.create({
  button: {
    position: 'absolute',
    right: 16,
    width: 72,
    height: 72,
    borderRadius: 36,
    backgroundColor: '#ffffff',
    borderWidth: 1,
    borderColor: 'rgba(3, 31, 56, 0.1)',
    alignItems: 'center',
    justifyContent: 'center',
    zIndex: 10,
    elevation: 4,
  },
  inline: {
    position: 'relative',
    right: 0,
    width: 46,
    height: 46,
    borderRadius: 23,
  },
  icon: { fontSize: 38 },
});