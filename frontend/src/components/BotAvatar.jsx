import Icon from "./Icon";

export default function BotAvatar() {
  return (
    <div className="w-8 h-8 rounded-full bg-espresso text-on-primary flex items-center justify-center shrink-0">
      <Icon name="bot" className="w-4 h-4" />
    </div>
  );
}
