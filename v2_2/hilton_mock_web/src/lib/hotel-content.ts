export const defaultContent = {
  headline: "A welcoming stay in the heart of Edinburgh",
  introduction:
    "Discover inviting rooms, relaxed dining and thoughtful service at our city-centre hotel. Walk to museums, independent shops and historic sights, then return to a peaceful retreat.",
  phone: "+44 1632 960052",
  checkIn: "3 pm",
  checkOut: "11 am",
  benefits: ["Member rates", "Flexible room choices", "Local experiences"],
  diningIntroduction:
    "From a relaxed breakfast to evening cocktails, find a space for every moment of your stay.",
  dining: [
    {
      name: "The Lantern Kitchen",
      imageTerm: "breakfast",
      hours: "06:30–10:30 daily",
      description:
        "A breakfast buffet with cooked dishes and continental options. Included only in rates marked Breakfast Included.",
    },
    {
      name: "Northbridge Lounge",
      imageTerm: "bar",
      hours: "12:00–23:00 daily",
      description:
        "Scottish-inspired dishes, cocktails and conversation in a relaxed setting.",
    },
  ],
  location: "Explore Edinburgh from our Lantern Square address.",
  transport: {
    Parking: ["Public parking nearby. No on-site parking."],
    Airports: ["Edinburgh airport; no airport shuttle."],
    Nearby: ["Historic city centre", "Museums and galleries"],
  },
  accessibility: [
    "Step-free lobby entrance",
    "Accessible rooms are identified in the room list. Read the features of the specific room before booking.",
  ],
};
export type HotelContent = {
  headline: string;
  introduction: string;
  phone: string;
  checkIn: string;
  checkOut: string;
  benefits: string[];
  diningIntroduction: string;
  dining: {
    name: string;
    imageTerm: string;
    hours: string;
    description: string;
  }[];
  location: string;
  transport: Record<string, string[]>;
  accessibility: string[];
};
