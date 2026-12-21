/* Decard — локальные звуки и необязательные внешние радиопотоки.
   Пользовательские композиции добавляются в music вручную, см. docs/audio/SOURCES.md. */
window.AUDIO_MANIFEST = {
  music: [],
  sfx: {
    // Набор Circuit из Decard-SFX.zip: 11 WAV для 15 игровых событий.
    play: "assets/audio/sfx/circuit/place.wav",
    summon: "assets/audio/sfx/circuit/place.wav",
    attack: "assets/audio/sfx/circuit/swing.wav",
    damage: "assets/audio/sfx/circuit/hit.wav",
    hero_damage: "assets/audio/sfx/circuit/heavy.wav",
    buff: "assets/audio/sfx/circuit/spell.wav",
    spell: "assets/audio/sfx/circuit/spell.wav",
    death: "assets/audio/sfx/circuit/break.wav",
    draw: "assets/audio/sfx/circuit/draw.wav",
    turn: "assets/audio/sfx/circuit/turn.wav",
    ui: "assets/audio/sfx/circuit/click.wav",
    error: "assets/audio/sfx/circuit/click.wav",
    match_start: "assets/audio/sfx/circuit/turn.wav",
    victory: "assets/audio/sfx/circuit/victory.wav",
    defeat: "assets/audio/sfx/circuit/defeat.wav",
  },
  radio: [
    {
      id: "ai-onair-main",
      title: "AI.OnAir — Main",
      stream: "https://stream.novaporta.de/listen/ai.onair/radio.mp3",
      homepage: "https://ai-onair.com/sender/?lang=en",
    },
    {
      id: "ai-onair-chill",
      title: "AI.OnAir — Chill Lounge",
      stream: "https://stream.novaporta.de/listen/chill_lounge/radio.mp3",
      homepage: "https://ai-onair.com/sender/?lang=en",
    },
  ],
};
