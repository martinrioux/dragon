# Original brief
This project will be used to manage a Dungeon and Dragon table with light effects, smoke and video. Here is the current hardware list:
- 9 DMX RGB spots with a USB DMX controller (https://www.amazon.ca/dp/B06XXDH8VY)
  - 1 spot for the game master
  - 6 spots for the players (3 on each long side)
- 8 philips hue lights
- One DMX smoke machine for entire room smoke effects
- One cool mist smoke machine for on table mini smoke effects
- 1 led strip around the central TV
- 1 TV used as minis background
- A speaker for sound effects
- A projector for on-table effects

This project should be used to manage everyting related to these aspects. The main objective is to set the scenes.

I want a scene builder, where various effects and colors can be set.
We need to have a way to register voice cue to trigger the scenes, though MQTT or other integration could trigger the scene (To confirm)
A scene could be as simple as having the dragon say something, or it could be blowing smoke at a certain rythm. There could be a background + light transition when entering the scene, lightning effects, rain effect, wind, etc.

We will want to interract with Twitch Chat (redeemed points, subscription, etc) also to trigger dragon voice and/or effect. We want a way for the dragon to speak what chat members types.

The dragon voice will be generated through TTS. We might pay for a higer quality TTS in the near future.

Change the project structure to best fit the needs of the project.
